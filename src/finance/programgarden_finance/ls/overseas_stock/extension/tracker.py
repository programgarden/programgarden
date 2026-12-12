
from programgarden_finance.ls.refresh_marks import (
    OPEN_ORDERS_CHECKED_SINCE, POSITIONS_CHECKED_SINCE, marks_refresh,
)
import logging
from decimal import Decimal
from typing import Dict, List, Optional, Callable, Any, Set
from datetime import datetime
import asyncio
import time
from copy import deepcopy

from .models import (
    StockPositionItem,
    StockBalanceInfo,
    StockOpenOrder,
    CommissionConfig,
    AccountPnLInfo,
)
from .calculator import StockPnLCalculator
from .subscription_manager import SubscriptionManager

logger = logging.getLogger(__name__)

SUCCESS_CODES = {"00000", "00001"}

NO_DATA_PATTERNS = ["없습니다", "없음", "no data", "not found", "조회내역"]


def is_no_data_response(rsp_cd: str, rsp_msg: str) -> bool:
    if rsp_cd in SUCCESS_CODES:
        return False
    msg_lower = (rsp_msg or "").lower()
    return any(pattern in msg_lower for pattern in NO_DATA_PATTERNS)


def _response_pages_complete(resp) -> bool:
    header = getattr(resp, "header", None)
    if header is None:
        return False
    cont = str(getattr(header, "tr_cont", "") or "").replace("\x00", "").strip()
    key = str(getattr(header, "tr_cont_key", "") or "").replace("\x00", "").strip()
    return cont in ("N", "0") and not key


class StockAccountTracker:
    
    DEFAULT_REFRESH_INTERVAL = 60
    DEFAULT_ORDER_DELAY = 3
    
    def __init__(
        self,
        accno_client,
        real_client=None,
        refresh_interval: int = DEFAULT_REFRESH_INTERVAL,
        commission_rates: Optional[Dict[str, Decimal]] = None,
        tax_rates: Optional[Dict[str, Decimal]] = None,
        tick_subscriptions: bool = True,
    ):
        self._accno_client = accno_client
        self._real_client = real_client
        self._refresh_interval = refresh_interval
        self.refresh_window = None
        self._tick_subscriptions = bool(tick_subscriptions)
        
        comm_rates = commission_rates or {"DEFAULT": Decimal("0.0025")}
        t_rates = tax_rates or {"DEFAULT": Decimal("0")}
        self._commission_config = CommissionConfig(
            commission_rates=comm_rates,
            tax_rates=t_rates
        )
        
        self._calculator = StockPnLCalculator(self._commission_config)
        
        self._subscription_manager = SubscriptionManager()
        
        self._positions: Dict[str, StockPositionItem] = {}
        self._positions_read_seq = 0
        self._positions_read_at = None
        self._positions_complete = False
        self._balances: Dict[str, StockBalanceInfo] = {}
        self._open_orders: Dict[str, StockOpenOrder] = {}
        self._current_prices: Dict[str, Decimal] = {}
        
        self._account_pnl: Optional[AccountPnLInfo] = None
        self._valuation_snapshot: Optional[dict] = None
        
        self._on_position_change_callbacks: List[Callable] = []
        self._on_balance_change_callbacks: List[Callable] = []
        self._on_open_orders_change_callbacks: List[Callable] = []
        self._on_account_pnl_change_callbacks: List[Callable] = []
        
        self._refresh_task: Optional[asyncio.Task] = None
        self._is_running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        self._last_errors: Dict[str, str] = {}
    
    async def start(self):
        if self._is_running:
            return
        
        self._is_running = True
        self._loop = asyncio.get_running_loop()

        if not self._real_client:
            raise ValueError(
                "real_client is required. "
                "Please provide real_client=overseas_stock().real() when creating tracker."
            )
        
        if not await self._real_client.is_connected():
            await self._real_client.connect()
        
        await self._fetch_all_data()
        
        await self._setup_subscriptions()
        
        self._refresh_task = asyncio.create_task(self._periodic_refresh())
    
    async def stop(self):
        self._is_running = False
        
        if self._refresh_task:
            self._refresh_task.cancel()
            try:
                await self._refresh_task
            except asyncio.CancelledError:
                pass
            self._refresh_task = None
        
        await self._cleanup_subscriptions()
    
    async def _fetch_all_data(self):
        await self._fetch_positions()
        
        await asyncio.sleep(2)
        
        await self._fetch_open_orders()
    
    @marks_refresh(POSITIONS_CHECKED_SINCE, "positions")
    async def _fetch_positions(self):
        self._valuation_snapshot = None
        try:
            from ..accno.COSOQ00201.blocks import COSOQ00201InBlock1
            from datetime import datetime as dt
            
            request = COSOQ00201InBlock1(
                    RecCnt=1,
                    BaseDt=dt.now().strftime("%Y%m%d"),
                    CrcyCode="ALL",
                    AstkBalTpCode="00"
                )
            tr = self._accno_client.cosoq00201(body=request)
            resp = await tr.req_async()
            from .valuation import stock_valuation_snapshot
            from datetime import timezone

            self._valuation_snapshot = stock_valuation_snapshot(
                resp, request, datetime.now(timezone.utc))
            
            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')

            resp_error = getattr(resp, 'error_msg', None)
            status = getattr(resp, 'status_code', None)
            if resp_error or status != 200:
                error_msg = f"[포지션 조회 실패] status={status} error_msg={resp_error!r}"
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return

            parse_warnings = getattr(resp, 'parse_warnings', None) or []
            if parse_warnings:
                error_msg = (
                    f"[포지션 조회 부분실패] {len(parse_warnings)}행 파싱 스킵 — "
                    f"기존 포지션 유지: {parse_warnings[0]}"
                )
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return

            if is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_positions] 보유종목 없음 (rsp_cd={rsp_cd}, msg={rsp_msg})")
                self._positions.clear()
                self._balances.clear()
                self._positions_complete = True
                self._positions_read_at = time.monotonic()
                self._positions_read_seq += 1
                self._notify_position_change()
                self._notify_balance_change()
                self._calculate_and_notify_account_pnl()
                self._last_errors.pop("positions", None)
                return
            
            if rsp_cd and rsp_cd not in SUCCESS_CODES:
                error_msg = f"[포지션 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return
            
            now = datetime.now()
            
            self._balances.clear()
            if hasattr(resp, 'block3') and resp.block3:
                for item in resp.block3:
                    balance = StockBalanceInfo(
                        currency_code=item.CrcyCode,
                        deposit=Decimal(str(item.FcurrDps)),
                        orderable_amount=Decimal(str(item.FcurrOrdAbleAmt)),
                        eval_amount=Decimal(str(item.FcurrEvalAmt)),
                        pnl_amount=Decimal(str(item.FcurrEvalPnlAmt)),
                        pnl_rate=Decimal(str(item.PnlRat)),
                        exchange_rate=Decimal(str(item.BaseXchrat)),
                        deposit_krw=Decimal(str(item.DpsConvEvalAmt)),
                        last_updated=now
                    )
                    self._balances[item.CrcyCode] = balance
            
            old_symbols = set(self._positions.keys())
            self._positions.clear()
            
            if hasattr(resp, 'block4') and resp.block4:
                for item in resp.block4:
                    symbol = item.ShtnIsuNo
                    position = StockPositionItem(
                        symbol=symbol,
                        symbol_name=item.JpnMktHanglIsuNm or symbol,
                        currency_code=item.CrcyCode,
                        quantity=Decimal(str(item.AstkBalQty)),
                        sellable_quantity=Decimal(str(item.AstkSellAbleQty)),
                        buy_price=Decimal(str(item.FcstckUprc)),
                        current_price=Decimal(str(item.OvrsScrtsCurpri)),
                        buy_amount=Decimal(str(item.FcurrBuyAmt)),
                        eval_amount=Decimal(str(item.FcurrEvalAmt)),
                        pnl_amount=Decimal(str(item.FcurrEvalPnlAmt)),
                        pnl_rate=Decimal(str(item.PnlRat)),
                        exchange_rate=Decimal(str(item.BaseXchrat)),
                        market_code=item.FcurrMktCode,
                        last_updated=now
                    )
                    self._positions[symbol] = position
                    self._current_prices[symbol] = position.current_price
            else:
                logger.debug("[_fetch_positions] 보유종목 없음")
            
            new_symbols = set(self._positions.keys())
            if old_symbols != new_symbols and self._real_client:
                await self._sync_tick_subscriptions()
            
            self._positions_complete = _response_pages_complete(resp)
            self._positions_read_at = time.monotonic()
            self._positions_read_seq += 1
            self._notify_position_change()
            self._notify_balance_change()
            self._calculate_and_notify_account_pnl()
            
            self._last_errors.pop("positions", None)
                
        except Exception as e:
            error_msg = f"[포지션 조회 실패] {str(e)}"
            self._valuation_snapshot = None
            self._last_errors["positions"] = error_msg
            logger.error(f"[_fetch_positions] 조회 실패: {e}", exc_info=True)
    
    def get_valuation_snapshot(self) -> Optional[dict]:
        return deepcopy(self._valuation_snapshot)

    @marks_refresh(OPEN_ORDERS_CHECKED_SINCE, "open_orders")
    async def _fetch_open_orders(self):
        try:
            from ..accno.COSAQ00102.blocks import COSAQ00102InBlock1
            from datetime import datetime as dt
            query_date = dt.now().strftime("%Y%m%d")
            
            tr = self._accno_client.cosaq00102(
                body=COSAQ00102InBlock1(
                    RecCnt=1,
                    QryTpCode="1",
                    BkseqTpCode="1",
                    OrdMktCode="00",
                    BnsTpCode="0",
                    IsuNo="",
                    SrtOrdNo=999999999,
                    OrdDt=query_date,
                    ExecYn="2",
                    CrcyCode="000",
                    ThdayBnsAppYn="1",
                    LoanBalHldYn="0"
                ),
            )
            resp = await tr.req_async()
            
            rsp_cd = getattr(resp, "rsp_cd", "")
            rsp_msg = getattr(resp, "rsp_msg", "")
            resp_error = getattr(resp, "error_msg", None)
            status = getattr(resp, "status_code", None)
            rows = getattr(resp, "block3", None) or []
            complete_empty = (
                not rows
                and "block3" in getattr(resp, "model_fields_set", ())
                and getattr(resp, "block1", None) is not None
                and getattr(resp, "block2", None) is not None
            )
            echo = getattr(resp, "block1", None)
            header = getattr(resp, "header", None)
            this_query_answered_completely = (
                complete_empty and status == 200
                and getattr(echo, "OrdDt", None) == query_date
                and getattr(echo, "OrdMktCode", None) == "%"
                and getattr(echo, "ThdayBnsAppYn", None) == "1"
                and getattr(echo, "BnsTpCode", None) == "0"
                and getattr(echo, "CrcyCode", None) == "000"
                and all(
                    str(getattr(echo, name, None)) == expected
                    for name, expected in (
                        ("QryTpCode", "1"), ("BkseqTpCode", "1"),
                        ("IsuNo", ""), ("SrtOrdNo", "999999999"),
                        ("ExecYn", "2"), ("LoanBalHldYn", "0"),
                    )
                    if name in getattr(echo, "model_fields_set", ())
                )
                and getattr(header, "tr_cont", None) == "N"
                and not getattr(header, "tr_cont_key", None)
            )
            observed_no_data = this_query_answered_completely and rsp_cd == "02679"
            completed_query = rsp_cd == "00136"
            completed_no_data = this_query_answered_completely and completed_query
            valid_empty = complete_empty and (rsp_cd == "00000" or completed_no_data or observed_no_data)
            if (
                resp is None or resp_error
                or (status is not None and status >= 400)
                or (rsp_cd not in SUCCESS_CODES and not completed_query and not observed_no_data)
                or (not rows and not valid_empty)
                or any(not item.OrdNo or item.OrdNo <= 0 for item in rows)
            ):
                error_msg = (
                    "COSAQ00102 returned no usable pending-order response: "
                    f"status_code={status}, rsp_cd={rsp_cd}, rsp_msg={rsp_msg}, "
                    f"error_msg={resp_error}"
                )
                self._last_errors["open_orders"] = error_msg
                logger.error("[_fetch_open_orders] %s", error_msg)
                return

            now = datetime.now()
            open_orders = {}
            
            if getattr(resp, 'block3', None):
                for item in resp.block3:
                    order = StockOpenOrder(
                        order_no=str(getattr(item, 'OrdNo', '') or ''),
                        symbol=getattr(item, 'ShtnIsuNo', '') or getattr(item, 'IsuNo', ''),
                        symbol_name=getattr(item, 'JpnMktHanglIsuNm', ''),
                        order_type=str(getattr(item, 'OrdPtnCode', '') or ''),
                        order_qty=getattr(item, 'OrdQty', 0),
                        order_price=Decimal(str(getattr(item, 'OvrsOrdPrc', 0) or 0)),
                        executed_qty=getattr(item, 'ExecQty', 0),
                        remaining_qty=getattr(item, 'UnercQty', 0),
                        order_time=getattr(item, 'OrdTime', ''),
                        order_status=str(getattr(item, 'OrdTrxPtnCode', '') or ''),
                        currency_code=getattr(item, 'CrcyCode', '') or 'USD',
                        last_updated=now
                    )
                    open_orders[order.order_no] = order
            else:
                logger.debug("[_fetch_open_orders] 미체결 주문 없음")
            
            self._open_orders = open_orders
            self._notify_open_orders_change()
            
            self._last_errors.pop("open_orders", None)
                
        except Exception as e:
            error_msg = f"[미체결 조회 실패] {str(e)}"
            self._last_errors["open_orders"] = error_msg
            logger.error(f"[_fetch_open_orders] 조회 실패: {e}", exc_info=True)
    
    async def _setup_subscriptions(self):
        if not self._real_client:
            return
        
        await self._sync_tick_subscriptions()
        
        await self._setup_order_subscriptions()
    
    async def _sync_tick_subscriptions(self):
        if not self._real_client or not self._tick_subscriptions:
            return
        
        gsc = self._real_client.GSC()
        target_symbols = set(self._positions.keys())
        
        prefixed_symbols = set()
        for symbol in target_symbols:
            pos = self._positions.get(symbol)
            if pos and pos.market_code:
                prefixed_symbols.add(f"{pos.market_code}{symbol}")
            else:
                prefixed_symbols.add(f"81{symbol}")
        
        await self._subscription_manager.sync_subscriptions(
            prefixed_symbols,
            subscribe_fn=lambda s: gsc.add_gsc_symbols([s]),
            unsubscribe_fn=lambda s: gsc.remove_gsc_symbols([s])
        )
        
        gsc.on_gsc_message(self._on_tick_received)
    
    async def _setup_order_subscriptions(self):
        if not self._real_client:
            return
        
        try:
            as0 = self._real_client.AS0()
            as0.on_as0_message(self._on_order_event)
        except Exception:
            pass
    
    async def _cleanup_subscriptions(self):
        if not self._real_client:
            return
        
        try:
            gsc = self._real_client.GSC()
            await self._subscription_manager.clear_all(
                unsubscribe_fn=lambda s: gsc.remove_gsc_symbols([s])
            )
        except Exception:
            pass
    
    def _on_tick_received(self, resp):
        try:
            if not resp or not hasattr(resp, 'body') or not resp.body:
                return
            
            body = resp.body
            if not hasattr(body, 'symbol') or not hasattr(body, 'price'):
                return
            
            symbol_raw = body.symbol
            price = Decimal(str(body.price))
            
            symbol = symbol_raw[2:] if len(symbol_raw) > 2 else symbol_raw
            
            self._current_prices[symbol] = price
            
            if symbol in self._positions:
                pos = self._positions[symbol]
                pos.current_price = price
                pos.last_updated = datetime.now()
                
                pnl = self._calculator.calculate_realtime_pnl(
                    symbol=symbol,
                    quantity=pos.quantity,
                    buy_price=pos.buy_price,
                    current_price=price,
                    currency=pos.currency_code,
                    exchange_rate=pos.exchange_rate if pos.exchange_rate > 0 else None
                )
                pos.realtime_pnl = pnl
                pos.pnl_amount = pnl.net_profit_foreign
                pos.pnl_rate = pnl.return_rate_percent
                pos.eval_amount = price * pos.quantity
                
                self._notify_position_change()
                self._calculate_and_notify_account_pnl()
                
        except Exception as e:
            print(f"[StockAccountTracker] 틱 처리 오류: {e}")
    
    def _on_order_event(self, resp):
        try:
            order_type = getattr(resp.body, 'sOrdxctPtnCode', '')
            
            if order_type in ('14', '12', '13'):
                self._schedule_coroutine(self._delayed_refresh())
                
        except Exception as e:
            print(f"[StockAccountTracker] 주문 이벤트 처리 오류: {e}")
    
    async def _delayed_refresh(self):
        await asyncio.sleep(self.DEFAULT_ORDER_DELAY)
        await self._fetch_all_data()
    
    async def _periodic_refresh(self):
        from programgarden_finance.ls.refresh_window import run_periodic_refresh
        await run_periodic_refresh(self)
    
    def _schedule_coroutine(self, coro):
        try:
            asyncio.get_running_loop()
            asyncio.create_task(coro)
        except RuntimeError:
            loop = self._loop
            if loop is not None:
                try:
                    asyncio.run_coroutine_threadsafe(coro, loop)
                except RuntimeError:
                    pass

    def _calculate_account_pnl(self) -> AccountPnLInfo:
        total_buy = Decimal("0")
        total_eval = Decimal("0")
        
        for pos in self._positions.values():
            total_buy += pos.buy_amount
            total_eval += pos.eval_amount
        
        total_pnl = total_eval - total_buy
        pnl_rate = (total_pnl / total_buy * 100) if total_buy > 0 else Decimal("0")
        
        return AccountPnLInfo(
            account_pnl_rate=pnl_rate,
            total_eval_amount=total_eval,
            total_buy_amount=total_buy,
            total_pnl_amount=total_pnl,
            position_count=len(self._positions),
            currency="USD",
            last_updated=datetime.now(),
        )
    
    def _calculate_and_notify_account_pnl(self):
        self._account_pnl = self._calculate_account_pnl()
        self._notify_account_pnl_change()
    
    def on_position_change(self, callback: Callable[[Dict[str, StockPositionItem]], Any]):
        self._on_position_change_callbacks.append(callback)
    
    def on_balance_change(self, callback: Callable[[Dict[str, StockBalanceInfo]], Any]):
        self._on_balance_change_callbacks.append(callback)
    
    def on_open_orders_change(self, callback: Callable[[Dict[str, StockOpenOrder]], Any]):
        self._on_open_orders_change_callbacks.append(callback)
    
    def on_account_pnl_change(self, callback: Callable[[AccountPnLInfo], Any]):
        self._on_account_pnl_change_callbacks.append(callback)
    
    def _notify_position_change(self):
        for callback in self._on_position_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    self._schedule_coroutine(callback(self._positions.copy()))
                else:
                    callback(self._positions.copy())
            except Exception:
                pass

    def _notify_balance_change(self):
        for callback in self._on_balance_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    self._schedule_coroutine(callback(self._balances.copy()))
                else:
                    callback(self._balances.copy())
            except Exception:
                pass

    def _notify_open_orders_change(self):
        for callback in self._on_open_orders_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    self._schedule_coroutine(callback(self._open_orders.copy()))
                else:
                    callback(self._open_orders.copy())
            except Exception:
                pass

    def _notify_account_pnl_change(self):
        if self._account_pnl is None:
            return

        for callback in self._on_account_pnl_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    self._schedule_coroutine(callback(self._account_pnl))
                else:
                    callback(self._account_pnl)
            except Exception:
                pass
    
    def get_positions(self) -> Dict[str, StockPositionItem]:
        return self._positions.copy()
    
    def get_position(self, symbol: str) -> Optional[StockPositionItem]:
        return self._positions.get(symbol)
    
    def get_balances(self) -> Dict[str, StockBalanceInfo]:
        return self._balances.copy()
    
    def get_balance(self, currency: str = "USD") -> Optional[StockBalanceInfo]:
        return self._balances.get(currency)
    
    def get_open_orders(self) -> Dict[str, StockOpenOrder]:
        return self._open_orders.copy()
    
    def get_account_pnl(self) -> Optional[AccountPnLInfo]:
        return self._account_pnl
    
    def get_last_errors(self) -> Dict[str, str]:
        return self._last_errors.copy()
    
    def get_current_price(self, symbol: str) -> Optional[Decimal]:
        return self._current_prices.get(symbol)
    
    async def refresh_now(self):
        await self._fetch_all_data()
    
    @property
    def commission_config(self) -> CommissionConfig:
        return self._commission_config
    
    def update_commission_config(
        self,
        commission_rates: Optional[Dict[str, Decimal]] = None,
        tax_rates: Optional[Dict[str, Decimal]] = None
    ):
        if commission_rates:
            self._commission_config.commission_rates.update(commission_rates)
        if tax_rates:
            self._commission_config.tax_rates.update(tax_rates)
        self._calculator.update_config(self._commission_config)
    
    @property
    def subscribed_symbols(self) -> Set[str]:
        return self._subscription_manager.subscribed_symbols
    
    @property
    def is_running(self) -> bool:
        return self._is_running
