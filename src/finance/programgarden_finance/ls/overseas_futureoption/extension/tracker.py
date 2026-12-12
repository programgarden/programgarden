
from programgarden_finance.ls.refresh_marks import (
    OPEN_ORDERS_CHECKED_SINCE, POSITIONS_CHECKED_SINCE, marks_refresh,
)
import logging
from copy import deepcopy
from decimal import Decimal
from typing import Dict, List, Optional, Callable, Any, Set
from datetime import datetime, timezone, timedelta
import time
from zoneinfo import ZoneInfo
import asyncio

logger = logging.getLogger(__name__)

from .models import (
    FuturesPositionItem,
    FuturesBalanceInfo,
    FuturesOpenOrder,
    AccountPnLInfo,
    FuturesCurrencyPnL,
)
from .calculator import (
    FuturesPnLCalculator,
    DEFAULT_FEE_PER_CONTRACT,
    compute_futures_pnl_rate,
    calculate_native_gross_pnl,
)
from .symbol_spec_manager import SymbolSpecManager, SymbolSpec
from .subscription_manager import SubscriptionManager
from .execution_history import normalize_broker_identity

SUCCESS_CODES = {"00000", "00001"}

NO_DATA_PATTERNS = ["없습니다", "없음", "no data", "not found", "조회내역"]


def is_no_data_response(rsp_cd: str, rsp_msg: str) -> bool:
    if rsp_cd in SUCCESS_CODES:
        return False
    msg_lower = (rsp_msg or "").lower()
    return any(pattern in msg_lower for pattern in NO_DATA_PATTERNS)


def _response_field_present(item, name: str) -> bool:
    fields = getattr(item, "model_fields_set", None)
    return name in fields if fields is not None else hasattr(item, name)


def _reported_decimal(item, name: str) -> Optional[Decimal]:
    if not _response_field_present(item, name):
        return None
    value = getattr(item, name, None)
    if value is None or value == "":
        return None
    try:
        amount = Decimal(str(value))
        return amount if amount.is_finite() else None
    except (ArithmeticError, TypeError, ValueError):
        return None


def _response_pages_complete(resp) -> bool:
    header = getattr(resp, "header", None)
    if header is None:
        return False
    cont = str(getattr(header, "tr_cont", "") or "").replace("\x00", "").strip()
    key = str(getattr(header, "tr_cont_key", "") or "").replace("\x00", "").strip()
    return cont in ("N", "0") and not key


class FuturesAccountTracker:
    
    DEFAULT_REFRESH_INTERVAL = 60
    DEFAULT_SPEC_REFRESH_HOURS = 6
    DEFAULT_ORDER_DELAY = 2
    
    def __init__(
        self,
        accno_client,
        market_client,
        real_client=None,
        refresh_interval: int = DEFAULT_REFRESH_INTERVAL,
        spec_refresh_hours: int = DEFAULT_SPEC_REFRESH_HOURS,
        commission_rate: Decimal = DEFAULT_FEE_PER_CONTRACT,
        capture_daily_snapshots: bool = False,
        tick_subscriptions: bool = True,
    ):
        self._accno_client = accno_client
        self._market_client = market_client
        self._real_client = real_client
        self._tick_subscriptions = bool(tick_subscriptions)
        self._refresh_interval = refresh_interval
        self.refresh_window = None
        self._commission_rate = commission_rate
        
        self._spec_manager = SymbolSpecManager(market_client, spec_refresh_hours)
        
        self._calculator = FuturesPnLCalculator(self._spec_manager, commission_rate)
        
        self._subscription_manager = SubscriptionManager()
        
        self._positions: Dict[str, FuturesPositionItem] = {}
        self._positions_read_seq = 0
        self._positions_read_at = None
        self._positions_complete = False
        self._position_evidence_errors: Dict[str, str] = {}
        self._balance: Optional[FuturesBalanceInfo] = None
        self._account_snapshot: Optional[Dict[str, Any]] = None
        self._capture_daily_snapshots = capture_daily_snapshots
        self._daily_account_snapshots: Optional[Dict[str, Any]] = None
        self._daily_snapshot_checked_at: Optional[float] = None
        self._daily_snapshot_lock = asyncio.Lock()
        self._open_orders: Dict[str, FuturesOpenOrder] = {}
        self._current_prices: Dict[str, Decimal] = {}
        
        self._account_pnl: Optional[AccountPnLInfo] = None
        
        self._on_position_change_callbacks: List[Callable] = []
        self._on_balance_change_callbacks: List[Callable] = []
        self._on_open_orders_change_callbacks: List[Callable] = []
        self._on_account_pnl_change_callbacks: List[Callable] = []
        
        self._refresh_task: Optional[asyncio.Task] = None
        self._order_refresh_task: Optional[asyncio.Task] = None
        self._order_refresh_pending = False
        self._event_loop: Optional[asyncio.AbstractEventLoop] = None
        self._fetch_lock = asyncio.Lock()
        self._is_running = False
        
        self._last_errors: Dict[str, str] = {}
    
    async def start(self):
        if self._is_running:
            return
        
        self._event_loop = asyncio.get_running_loop()
        self._is_running = True
        
        await self._spec_manager.initialize()
        
        if not self._real_client:
            raise ValueError(
                "real_client is required. "
                "Please provide real_client=overseas_futureoption().real() when creating tracker."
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
        
        self._order_refresh_pending = False
        if self._order_refresh_task:
            self._order_refresh_task.cancel()
            try:
                await self._order_refresh_task
            except asyncio.CancelledError:
                pass
            self._order_refresh_task = None

        await self._spec_manager.stop()
        
        await self._cleanup_subscriptions()
    
    async def _fetch_all_data(self):
        async with self._fetch_lock:
            await self._fetch_all_data_locked()

    async def _fetch_all_data_locked(self):
        await self._fetch_positions()
        
        await asyncio.sleep(1)
        
        await self._fetch_balance()
        
        await asyncio.sleep(1)
        
        await self._fetch_open_orders()
        if self._capture_daily_snapshots:
            await self._fetch_daily_account_snapshots()

    async def _fetch_daily_account_snapshots(self):
        from ..accno.CIDBQ03000.blocks import CIDBQ03000InBlock1
        from .account_snapshot import futures_account_snapshot

        async with self._daily_snapshot_lock:
            if (self._daily_snapshot_checked_at is not None
                    and time.monotonic() - self._daily_snapshot_checked_at < 300):
                return
            today = datetime.now(ZoneInfo("Asia/Seoul")).date()
            entries = []
            for day in (today - timedelta(days=1), today):
                await asyncio.sleep(1)
                requested_date = day.strftime("%Y%m%d")
                body = CIDBQ03000InBlock1(RecCnt=1, AcntTpCode="1", TrdDt=requested_date)
                snapshot = None
                try:
                    response = await asyncio.wait_for(
                        self._accno_client.CIDBQ03000(body=body).req_async(), timeout=30,
                    )
                    snapshot = futures_account_snapshot(response, body, datetime.now(timezone.utc))
                except Exception:
                    logger.debug("Dated account observation unavailable")
                entries.append({"requested_date": requested_date, "snapshot": snapshot})
            self._daily_account_snapshots = {
                "version": 1, "source": "CIDBQ03000",
                "observed_at": datetime.now(timezone.utc).isoformat(), "entries": entries,
            }
            self._daily_snapshot_checked_at = time.monotonic()
            self._notify_balance_change()
    
    @marks_refresh(POSITIONS_CHECKED_SINCE, "positions")
    async def _fetch_positions(self):
        logger.debug("[_fetch_positions] 조회 시작")
        
        try:
            from ..accno.CIDBQ01500.blocks import CIDBQ01500InBlock1
            from datetime import datetime as dt
            
            query_date = dt.now().strftime("%Y%m%d")
            logger.debug(f"[_fetch_positions] 요청 파라미터: QryDt={query_date}")
            
            tr = self._accno_client.CIDBQ01500(
                body=CIDBQ01500InBlock1(
                    RecCnt=1,
                    AcntTpCode="1",
                    QryDt=query_date,
                    BalTpCode="1",
                    FcmAcntNo=""
                ),
            )
            resp = await tr.req_async()
            
            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')
            logger.debug(f"[_fetch_positions] rsp_cd={rsp_cd}, rsp_msg={rsp_msg}")
            logger.debug(f"[_fetch_positions] error_msg={getattr(resp, 'error_msg', None)}")

            status = getattr(resp, 'status_code', None)
            resp_error = getattr(resp, 'error_msg', None)
            if status != 200 or resp_error:
                error_msg = f"[포지션 조회 실패] status={status} error_msg={resp_error!r}"
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return

            if is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_positions] 보유 포지션 없음 (rsp_cd={rsp_cd}, msg={rsp_msg})")
                self._positions.clear()
                self._position_evidence_errors.clear()
                self._positions_complete = True
                self._positions_read_at = time.monotonic()
                self._positions_read_seq += 1
                self._notify_position_change()
                self._last_errors.pop("positions", None)
                return
            
            if rsp_cd and rsp_cd not in SUCCESS_CODES and not (hasattr(resp, 'block2') and resp.block2):
                error_msg = f"[포지션 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return

            if "block2" not in getattr(resp, 'model_fields_set', ()):
                error_msg = f"[포지션 조회 실패] OutBlock2 없음 (rsp_cd={rsp_cd}, msg={rsp_msg})"
                self._last_errors["positions"] = error_msg
                logger.error(f"[_fetch_positions] {error_msg}")
                return
            
            block2_count = len(resp.block2) if hasattr(resp, 'block2') and resp.block2 else 0
            logger.debug(f"[_fetch_positions] block2 개수: {block2_count}")
            
            if hasattr(resp, 'block2') and resp.block2:
                first = resp.block2[0]
                logger.debug(
                    f"[_fetch_positions] 첫번째 포지션: "
                    f"IsuCodeVal={getattr(first, 'IsuCodeVal', '')}, "
                    f"IsuNm={getattr(first, 'IsuNm', '')}, "
                    f"BalQty={getattr(first, 'BalQty', 0)}, "
                    f"BnsTpCode={getattr(first, 'BnsTpCode', '')}, "
                    f"PchsPrc={getattr(first, 'PchsPrc', 0)}, "
                    f"OvrsDrvtNowPrc={getattr(first, 'OvrsDrvtNowPrc', 0)}"
                )
            
            now = datetime.now()
            old_symbols = set(self._positions.keys())
            self._positions.clear()
            self._position_evidence_errors.clear()
            
            if hasattr(resp, 'block2') and resp.block2:
                for item in resp.block2:
                    symbol = getattr(item, 'IsuCodeVal', '')
                    is_long = getattr(item, 'BnsTpCode', '2') == '2'
                    currency = str(getattr(item, 'CrcyCodeVal', '') or '').strip()
                    
                    spec = self._spec_manager.get_spec(symbol)
                    exchange_code = spec.exchange_code if spec else ""
                    if not exchange_code:
                        logger.warning(f"[_fetch_positions] {symbol}의 exchange_code를 찾을 수 없음")
                    
                    position = FuturesPositionItem(
                        symbol=symbol,
                        symbol_name=getattr(item, 'IsuNm', ''),
                        exchange_code=exchange_code,
                        is_long=is_long,
                        quantity=int(getattr(item, 'BalQty', 0)),
                        entry_price=Decimal(str(getattr(item, 'PchsPrc', 0))),
                        current_price=Decimal(str(getattr(item, 'OvrsDrvtNowPrc', 0))),
                        broker_pnl_amount=_reported_decimal(item, 'AbrdFutsEvalPnlAmt'),
                        opening_margin=Decimal(str(getattr(item, 'CsgnMgn', 0))),
                        maintenance_margin=Decimal(str(getattr(item, 'MaintMgn', 0))),
                        margin_call_rate=Decimal(str(getattr(item, 'MgnclRat', 0))),
                        currency=currency,
                        last_updated=now
                    )
                    
                    self._current_prices[symbol] = position.current_price
                    for field_name, reason in (
                        ("PchsPrc", "missing_position_entry_price"),
                        ("BalQty", "missing_position_quantity"),
                        ("BnsTpCode", "missing_position_side"),
                    ):
                        if not _response_field_present(item, field_name):
                            self._position_evidence_errors[symbol] = reason
                            break
                    if (symbol not in self._position_evidence_errors
                            and getattr(item, "BnsTpCode", None) not in ("1", "2")):
                        self._position_evidence_errors[symbol] = "invalid_position_side"
                    self._update_native_pnl(position,
                        current_price_available=_response_field_present(item, "OvrsDrvtNowPrc"))
                    
                    position.pnl_rate = Decimal(str(compute_futures_pnl_rate(
                        position.entry_price, position.current_price, is_long
                    )))

                    self._positions[symbol] = position
                    logger.debug(f"[_fetch_positions] 포지션 추가: {symbol}@{exchange_code} ({'LONG' if is_long else 'SHORT'}) x{position.quantity}")
                
                logger.debug(f"[_fetch_positions] 총 {len(self._positions)}개 포지션 로드 완료")
            else:
                logger.debug("[_fetch_positions] 보유 포지션 없음")
            
            new_symbols = set(self._positions.keys())
            if old_symbols != new_symbols and self._real_client:
                await self._sync_tick_subscriptions()
            
            self._positions_complete = _response_pages_complete(resp)
            self._positions_read_at = time.monotonic()
            self._positions_read_seq += 1
            self._notify_position_change()
            
            self._last_errors.pop("positions", None)
                
        except Exception as e:
            error_msg = f"[포지션 조회 실패] {str(e)}"
            self._last_errors["positions"] = error_msg
            logger.error(f"[_fetch_positions] 조회 실패: {e}", exc_info=True)
    
    async def _fetch_balance(self):
        logger.debug("[_fetch_balance] 조회 시작")
        self._account_snapshot = None
        
        try:
            from ..accno.CIDBQ03000.blocks import CIDBQ03000InBlock1
            from .account_snapshot import futures_account_snapshot
            
            body = CIDBQ03000InBlock1(
                RecCnt=1,
                AcntTpCode="1",
                TrdDt=""
            )
            tr = self._accno_client.CIDBQ03000(body=body)
            resp = await tr.req_async()
            self._account_snapshot = futures_account_snapshot(
                resp, body, datetime.now(timezone.utc)
            )
            
            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')
            logger.debug(f"[_fetch_balance] rsp_cd={rsp_cd}, rsp_msg={rsp_msg}")
            logger.debug(f"[_fetch_balance] error_msg={getattr(resp, 'error_msg', None)}")
            
            if is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_balance] 예수금 데이터 없음 (rsp_cd={rsp_cd}, msg={rsp_msg})")
                self._balance = None
                self._notify_balance_change()
                self._last_errors.pop("balance", None)
                return
            
            if rsp_cd and rsp_cd not in SUCCESS_CODES and not (hasattr(resp, 'block2') and resp.block2):
                error_msg = f"[예수금 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["balance"] = error_msg
                logger.error(f"[_fetch_balance] {error_msg}")
                return
            
            block2_count = len(resp.block2) if hasattr(resp, 'block2') and resp.block2 else 0
            logger.debug(f"[_fetch_balance] block2 개수: {block2_count}")
            
            now = datetime.now()
            
            if hasattr(resp, 'block2') and resp.block2:
                item = None
                for b in resp.block2:
                    currency_code = getattr(b, 'CrcyObjCode', '')
                    logger.debug(f"[_fetch_balance] 통화별 데이터: {currency_code}")
                    if currency_code == 'USD':
                        item = b
                        break
                if item is None and resp.block2:
                    item = resp.block2[0]
                
                if item:
                    self._balance = FuturesBalanceInfo(
                        deposit=Decimal(str(getattr(item, 'OvrsFutsDps', 0))),
                        total_margin=Decimal(str(getattr(item, 'AbrdFutsCsgnMgn', 0))),
                        orderable_amount=Decimal(str(getattr(item, 'AbrdFutsOrdAbleAmt', 0))),
                        withdrawable_amount=Decimal(str(getattr(item, 'AbrdFutsWthdwAbleAmt', 0))),
                        pnl_amount=Decimal(str(getattr(item, 'AbrdFutsEvalPnlAmt', 0))),
                        realized_pnl=Decimal(str(getattr(item, 'AbrdFutsLqdtPnlAmt', 0))),
                        currency=getattr(item, 'CrcyObjCode', 'USD'),
                        last_updated=now
                    )
                    
                    logger.debug("Balance refresh completed")
                    
                    self._notify_balance_change()
            else:
                logger.debug("[_fetch_balance] 예수금 데이터 없음")
                self._balance = None
                self._notify_balance_change()
            
            self._last_errors.pop("balance", None)
                
        except Exception as e:
            self._account_snapshot = None
            error_msg = f"[예수금 조회 실패] {str(e)}"
            self._last_errors["balance"] = error_msg
            logger.error(f"[_fetch_balance] 조회 실패: {e}", exc_info=True)
    
    def _open_order_from_row(self, item, now: datetime) -> Optional[FuturesOpenOrder]:
        order_no = normalize_broker_identity(getattr(item, 'OvrsFutsOrdNo', None))
        if order_no is None:
            return None
        remaining = getattr(item, 'UnercQty', 0) or 0
        if remaining <= 0:
            return None
        symbol = str(getattr(item, 'IsuCodeVal', '') or '').strip()
        spec = self._spec_manager.get_spec(symbol)
        return FuturesOpenOrder(
            order_no=order_no,
            symbol=symbol,
            symbol_name=getattr(item, 'IsuNm', ''),
            exchange_code=spec.exchange_code if spec else "",
            is_long=getattr(item, 'BnsTpCode', '') == '2',
            order_type=getattr(item, 'AbrdFutsOrdPtnCode', ''),
            order_qty=getattr(item, 'OrdQty', 0),
            order_price=Decimal(str(getattr(item, 'OvrsDrvtOrdPrc', 0))),
            executed_qty=getattr(item, 'ExecQty', 0),
            remaining_qty=remaining,
            order_time=getattr(item, 'OrdTime', ''),
            order_status=getattr(item, 'FutsOrdStatCode', ''),
            last_updated=now,
        )

    @marks_refresh(OPEN_ORDERS_CHECKED_SINCE, "open_orders")
    async def _fetch_open_orders(self):
        logger.debug("[_fetch_open_orders] 조회 시작")
        
        try:
            from ..accno.CIDBQ01800.blocks import CIDBQ01800InBlock1
            from datetime import datetime as dt
            
            query_date = dt.now().strftime("%Y%m%d")
            logger.debug(f"[_fetch_open_orders] 요청 파라미터: OrdDt={query_date}")
            
            tr = self._accno_client.CIDBQ01800(
                body=CIDBQ01800InBlock1(
                    RecCnt=1,
                    IsuCodeVal="",
                    OrdDt=query_date,
                    ThdayTpCode="",
                    OrdStatCode="2",
                    BnsTpCode="0",
                    QryTpCode="1",
                    OrdPtnCode="00",
                    OvrsDrvtFnoTpCode="A"
                ),
            )
            resp = await tr.req_async()
            
            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')
            logger.debug(f"[_fetch_open_orders] rsp_cd={rsp_cd}, rsp_msg={rsp_msg}")
            logger.debug(f"[_fetch_open_orders] error_msg={getattr(resp, 'error_msg', None)}")
            
            if is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_open_orders] 미체결 주문 없음 (rsp_cd={rsp_cd}, msg={rsp_msg})")
                self._open_orders.clear()
                self._notify_open_orders_change()
                self._last_errors.pop("open_orders", None)
                return
            
            if rsp_cd and rsp_cd not in SUCCESS_CODES and not (hasattr(resp, 'block2') and resp.block2):
                error_msg = f"[미체결 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["open_orders"] = error_msg
                logger.error(f"[_fetch_open_orders] {error_msg}")
                return
            
            block2_count = len(resp.block2) if hasattr(resp, 'block2') and resp.block2 else 0
            logger.debug(f"[_fetch_open_orders] block2 개수: {block2_count}")
            
            now = datetime.now()
            self._open_orders.clear()
            
            if hasattr(resp, 'block2') and resp.block2:
                for item in resp.block2:
                    order = self._open_order_from_row(item, now)
                    if order is None:
                        continue
                    self._open_orders[order.order_no] = order
                    logger.debug(
                        f"[_fetch_open_orders] 미체결 추가: #{order.order_no} "
                        f"{order.symbol}@{order.exchange_code} {'매수' if order.is_long else '매도'} "
                        f"{order.order_qty}계약 @{order.order_price}"
                    )
                
                logger.debug(f"[_fetch_open_orders] 총 {len(self._open_orders)}개 미체결 로드 완료")
            else:
                logger.debug("[_fetch_open_orders] 미체결 주문 없음")
            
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
        
        ovc = self._real_client.OVC()
        target_symbols = set(self._positions.keys())
        
        await self._subscription_manager.sync_subscriptions(
            target_symbols,
            subscribe_fn=lambda s: ovc.add_ovc_symbols([s]),
            unsubscribe_fn=lambda s: ovc.remove_ovc_symbols([s])
        )
        
        ovc.on_ovc_message(self._on_tick_received)
    
    async def _setup_order_subscriptions(self):
        if not self._real_client:
            return
        
        try:
            tc2 = self._real_client.TC2()
            tc2.on_tc2_message(self._on_order_event)
            self._real_client.TC3().on_tc3_message(self._on_order_event)
        except Exception:
            pass
    
    async def _cleanup_subscriptions(self):
        if not self._real_client:
            return
        
        for name in ("TC2", "TC3"):
            try:
                stream = getattr(self._real_client, name)()
                getattr(stream, f"on_remove_{name.lower()}_message")(self._on_order_event)
            except Exception:
                pass
        try:
            ovc = self._real_client.OVC()
            ovc.on_remove_ovc_message(self._on_tick_received)
            await self._subscription_manager.clear_all(
                unsubscribe_fn=lambda s: ovc.remove_ovc_symbols([s])
            )
        except Exception:
            pass
    
    def _on_tick_received(self, resp):
        try:
            if not resp or not resp.body:
                return
            
            symbol = getattr(resp.body, 'symbol', None)
            curpr = getattr(resp.body, 'curpr', None)
            
            if not symbol or curpr is None:
                return
            
            price = Decimal(str(curpr))
            
            self._current_prices[symbol] = price
            
            if symbol in self._positions:
                pos = self._positions[symbol]
                pos.current_price = price
                pos.last_updated = datetime.now()
                
                self._update_native_pnl(pos)
                pos.pnl_rate = Decimal(str(compute_futures_pnl_rate(
                    pos.entry_price, price, pos.is_long
                )))
                
                self._notify_position_change()
                
        except Exception as e:
            logger.error(f"[_on_tick_received] 틱 처리 오류: {e}")
    
    def _on_order_event(self, resp):
        body = getattr(resp, "body", None)
        if getattr(body, "svc_id", "") not in {"HO02", "CH01"}:
            return
        loop = self._event_loop
        if not self._is_running or loop is None or loop.is_closed():
            return

        def schedule():
            if not self._is_running:
                return
            self._order_refresh_pending = True
            if self._order_refresh_task is None or self._order_refresh_task.done():
                self._order_refresh_task = loop.create_task(self._delayed_refresh())

        try:
            loop.call_soon_threadsafe(schedule)
        except RuntimeError:
            if not loop.is_closed():
                raise

    async def _delayed_refresh(self):
        while self._is_running and self._order_refresh_pending:
            await asyncio.sleep(self.DEFAULT_ORDER_DELAY)
            if not self._is_running:
                return
            self._order_refresh_pending = False
            await self._fetch_all_data()

    async def _periodic_refresh(self):
        from programgarden_finance.ls.refresh_window import run_periodic_refresh
        await run_periodic_refresh(self)
    
    def on_position_change(self, callback: Callable[[Dict[str, FuturesPositionItem]], Any]):
        self._on_position_change_callbacks.append(callback)
    
    def on_balance_change(self, callback: Callable[[Optional[FuturesBalanceInfo]], Any]):
        self._on_balance_change_callbacks.append(callback)
    
    def on_open_orders_change(self, callback: Callable[[Dict[str, FuturesOpenOrder]], Any]):
        self._on_open_orders_change_callbacks.append(callback)
    
    def on_account_pnl_change(self, callback: Callable[[AccountPnLInfo], Any]):
        self._on_account_pnl_change_callbacks.append(callback)
    
    def _update_native_pnl(self, pos: FuturesPositionItem, *, current_price_available: bool = True) -> None:
        pos.pnl_amount = None
        pos.pnl_currency = None
        pos.pnl_basis = None
        pos.pnl_status = "unavailable"
        pos.pnl_unavailable_reason = None
        pos.realtime_pnl = None
        try:
            spec = self._spec_manager.get_spec(pos.symbol)
            if spec is None:
                raise ValueError("missing_symbol_spec")
            if not pos.currency:
                raise ValueError("missing_position_currency")
            if spec.currency.strip().upper() != pos.currency.strip().upper():
                raise ValueError("position_spec_currency_mismatch")
            evidence_error = self._position_evidence_errors.get(pos.symbol)
            if evidence_error:
                raise ValueError(evidence_error)
            if not current_price_available:
                raise ValueError("missing_position_current_price")
            pnl = calculate_native_gross_pnl(spec=spec, quantity=pos.quantity,
                entry_price=pos.entry_price, current_price=pos.current_price, is_long=pos.is_long)
            pos.pnl_amount = pnl.amount
            pos.pnl_currency = pnl.currency
            pos.pnl_basis = pnl.basis
            pos.pnl_status = "available"
        except (ArithmeticError, TypeError, ValueError) as exc:
            pos.pnl_unavailable_reason = str(exc)

    def _calculate_account_pnl(self) -> AccountPnLInfo:
        grouped: Dict[str, FuturesCurrencyPnL] = {}
        unavailable = 0
        incompatible_basis = False
        for pos in self._positions.values():
            if (pos.pnl_status != "available" or pos.pnl_amount is None
                    or not pos.pnl_amount.is_finite() or not pos.pnl_currency
                    or not pos.currency or pos.pnl_currency != pos.currency.strip().upper()
                    or pos.pnl_basis != "estimated_gross_price_change"):
                unavailable += 1
                incompatible_basis |= pos.pnl_basis not in (None, "estimated_gross_price_change")
                continue
            currency = pos.pnl_currency
            if currency not in grouped:
                grouped[currency] = FuturesCurrencyPnL(currency=currency,
                    total_pnl_amount=Decimal("0"), position_count=0)
            grouped[currency].total_pnl_amount += pos.pnl_amount
            grouped[currency].position_count += 1

        reason = None
        if not self._positions:
            reason = "no_positions"
        elif incompatible_basis:
            reason = "incompatible_monetary_basis"
        elif unavailable:
            reason = "unavailable_positions"
        elif len(grouped) != 1:
            reason = "mixed_currencies"
        available = reason is None
        only = next(iter(grouped.values())) if available else None
        return AccountPnLInfo(
            total_pnl_amount=only.total_pnl_amount if only else None,
            position_count=len(self._positions),
            currency=only.currency if only else None,
            pnl_status="available" if available else "unavailable",
            pnl_basis="estimated_gross_price_change" if available else None,
            pnl_unavailable_reason=reason,
            pnl_by_currency=grouped,
            unavailable_position_count=unavailable,
            last_updated=datetime.now(),
        )
    
    def _calculate_and_notify_account_pnl(self):
        self._account_pnl = self._calculate_account_pnl()
        self._notify_account_pnl_change()
    
    def _notify_position_change(self):
        for callback in self._on_position_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    asyncio.create_task(callback(self._positions.copy()))
                else:
                    callback(self._positions.copy())
            except Exception:
                pass
        
        self._calculate_and_notify_account_pnl()
    
    def _notify_balance_change(self):
        for callback in self._on_balance_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    asyncio.create_task(callback(self._balance))
                else:
                    callback(self._balance)
            except Exception:
                pass
    
    def _notify_open_orders_change(self):
        for callback in self._on_open_orders_change_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    asyncio.create_task(callback(self._open_orders.copy()))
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
                    asyncio.create_task(callback(self._account_pnl))
                else:
                    callback(self._account_pnl)
            except Exception:
                pass
    
    def get_positions(self) -> Dict[str, FuturesPositionItem]:
        return self._positions.copy()
    
    def get_position(self, symbol: str) -> Optional[FuturesPositionItem]:
        return self._positions.get(symbol)
    
    def get_balance(self) -> Optional[FuturesBalanceInfo]:
        return self._balance

    def get_account_snapshot(self) -> Optional[Dict[str, Any]]:
        return deepcopy(self._account_snapshot)

    def get_daily_account_snapshots(self) -> Optional[Dict[str, Any]]:
        return deepcopy(self._daily_account_snapshots)
    
    def get_open_orders(self) -> Dict[str, FuturesOpenOrder]:
        return self._open_orders.copy()
    
    def get_account_pnl(self) -> Optional[AccountPnLInfo]:
        return self._account_pnl
    
    def get_last_errors(self) -> Dict[str, str]:
        return self._last_errors.copy()
    
    def get_current_price(self, symbol: str) -> Optional[Decimal]:
        return self._current_prices.get(symbol)
    
    def get_symbol_spec(self, symbol: str) -> Optional[SymbolSpec]:
        return self._spec_manager.get_spec(symbol)
    
    async def refresh_now(self):
        await self._fetch_all_data()
    
    async def force_refresh_specs(self):
        await self._spec_manager.force_refresh()
    
    @property
    def spec_manager(self) -> SymbolSpecManager:
        return self._spec_manager
    
    @property
    def available_symbols(self) -> List[str]:
        return self._spec_manager.available_symbols
    
    @property
    def available_base_products(self) -> List[str]:
        return self._spec_manager.available_base_products
    
    @property
    def subscribed_symbols(self) -> Set[str]:
        return self._subscription_manager.subscribed_symbols
    
    @property
    def is_running(self) -> bool:
        return self._is_running
    
    @property
    def commission_rate(self) -> Decimal:
        return self._commission_rate
    
    def set_commission_rate(self, rate: Decimal):
        self._commission_rate = rate
        self._calculator = FuturesPnLCalculator(self._spec_manager, rate)
