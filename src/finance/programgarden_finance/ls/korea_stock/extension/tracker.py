
from programgarden_finance.ls.refresh_marks import (
    OPEN_ORDERS_CHECKED_SINCE, POSITIONS_CHECKED_SINCE, marks_refresh,
)
import logging
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Callable, Any, Set
from datetime import datetime
import asyncio
import time

from .models import (
    KrStockPositionItem,
    KrStockBalanceInfo,
    KrStockOpenOrder,
    KrCommissionConfig,
    KrAccountPnLInfo,
)
from .valuation import collect_domestic_position_evidence, collect_domestic_trading_positions
from .calculator import KrStockPnLCalculator
from .subscription_manager import SubscriptionManager

logger = logging.getLogger(__name__)

SUCCESS_CODES = {"00000", "00001", "00136"}

NO_DATA_PATTERNS = ["없습니다", "없음", "no data", "not found", "조회내역"]

SUCCESS_MSG_PATTERNS = ["조회가 완료", "정상"]


def _is_success_response(rsp_cd: str, rsp_msg: str) -> bool:
    if rsp_cd in SUCCESS_CODES:
        return True
    msg = (rsp_msg or "")
    return any(pattern in msg for pattern in SUCCESS_MSG_PATTERNS)


def _is_no_data_response(rsp_cd: str, rsp_msg: str) -> bool:
    if _is_success_response(rsp_cd, rsp_msg):
        return False
    msg_lower = (rsp_msg or "").lower()
    return any(pattern in msg_lower for pattern in NO_DATA_PATTERNS)


def _is_kospi_market(marketgb: str) -> bool:
    return marketgb in ("1", "10")


class KrStockAccountTracker:

    DEFAULT_REFRESH_INTERVAL = 60
    DEFAULT_ORDER_DELAY = 3

    def __init__(
        self,
        accno_client,
        real_client=None,
        refresh_interval: int = DEFAULT_REFRESH_INTERVAL,
        commission_rate: Optional[Decimal] = None,
        tick_subscriptions: bool = True,
    ):
        self._accno_client = accno_client
        self._real_client = real_client
        self._tick_subscriptions = bool(tick_subscriptions)
        self._refresh_interval = refresh_interval
        self.refresh_window = None

        config_kwargs = {}
        if commission_rate is not None:
            config_kwargs["commission_rate"] = commission_rate
        self._commission_config = KrCommissionConfig(**config_kwargs)

        self._calculator = KrStockPnLCalculator(self._commission_config)

        self._s3_subscription_manager = SubscriptionManager()
        self._k3_subscription_manager = SubscriptionManager()

        self._positions: Dict[str, KrStockPositionItem] = {}
        self._positions_read_seq = 0
        self._positions_read_at = None
        self._balance: Optional[KrStockBalanceInfo] = None
        self._open_orders: Dict[int, KrStockOpenOrder] = {}
        self._current_prices: Dict[str, int] = {}

        self._account_pnl: Optional[KrAccountPnLInfo] = None

        self._account_summary: Dict[str, int] = {}
        self._position_evidence = None
        self._refresh_lock = asyncio.Lock()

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
                "Please provide real_client=korea_stock().real() when creating tracker."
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
        if self._refresh_lock.locked():
            return
        async with self._refresh_lock:
            self._position_evidence = None
            await self._fetch_positions()
            await asyncio.sleep(2)
            try:
                self._position_evidence = await collect_domestic_position_evidence(self._accno_client)
                self._last_errors.pop("position_evidence", None)
            except Exception as error:
                self._last_errors["position_evidence"] = type(error).__name__
            self._calculate_and_notify_account_pnl()
            await asyncio.sleep(2)
            await self._fetch_balance()
            await asyncio.sleep(2)
            await self._fetch_open_orders()

    @marks_refresh(POSITIONS_CHECKED_SINCE, "positions")
    async def _fetch_positions(self):
        try:
            resp, rows = await collect_domestic_trading_positions(self._accno_client)

            now = datetime.now()
            old_symbols = set(self._positions.keys())

            if resp.cont_block:
                self._account_summary = {
                    "sunamt": resp.cont_block.sunamt,
                    "dtsunik": resp.cont_block.dtsunik,
                    "mamt": resp.cont_block.mamt,
                    "tappamt": resp.cont_block.tappamt,
                    "tdtsunik": resp.cont_block.tdtsunik,
                }

            new_positions = {}
            new_prices = {}

            if rows:
                for item in rows:
                    symbol = item.expcode
                    position = KrStockPositionItem(
                        symbol=symbol,
                        symbol_name=item.hname,
                        quantity=item.janqty,
                        sellable_quantity=item.mdposqt,
                        buy_price=item.pamt,
                        current_price=item.price,
                        buy_amount=item.mamt,
                        eval_amount=item.appamt,
                        pnl_amount=item.dtsunik,
                        pnl_rate=item.sunikrt,
                        market=item.marketgb,
                        last_updated=now,
                    )
                    new_positions[symbol] = position
                    new_prices[symbol] = item.price
            else:
                logger.debug("[_fetch_positions] 보유종목 없음")

            self._positions = new_positions
            self._current_prices = new_prices

            new_symbols = set(self._positions.keys())
            if old_symbols != new_symbols and self._real_client:
                await self._sync_tick_subscriptions()

            self._positions_read_at = time.monotonic()
            self._positions_read_seq += 1
            self._notify_position_change()
            self._calculate_and_notify_account_pnl()
            self._last_errors.pop("positions", None)

        except Exception as e:
            error_msg = f"[포지션 조회 실패] {str(e)}"
            self._last_errors["positions"] = error_msg
            logger.error(f"[_fetch_positions] 조회 실패: {e}", exc_info=True)

    async def _fetch_balance(self):
        try:
            from ..accno.CSPAQ22200.blocks import CSPAQ22200InBlock1

            tr = self._accno_client.cspaq22200(
                body=CSPAQ22200InBlock1(BalCreTp="0"),
            )
            resp = await tr.req_async()

            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')

            if _is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_balance] 예수금 데이터 없음 (rsp_cd={rsp_cd})")
                self._last_errors.pop("balance", None)
                return

            if not _is_success_response(rsp_cd, rsp_msg):
                error_msg = f"[예수금 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["balance"] = error_msg
                logger.error(f"[_fetch_balance] {error_msg}")
                return

            now = datetime.now()

            if resp.block2:
                b = resp.block2
                self._balance = KrStockBalanceInfo(
                    deposit=b.Dps,
                    d1_deposit=b.D1Dps,
                    d2_deposit=b.D2Dps,
                    orderable_amount=b.MnyOrdAbleAmt,
                    substitute_amount=b.SubstAmt,
                    margin_cash=b.MgnMny,
                    receivable_amount=b.RcvblAmt,
                    last_updated=now,
                )

            self._notify_balance_change()
            self._last_errors.pop("balance", None)

        except Exception as e:
            error_msg = f"[예수금 조회 실패] {str(e)}"
            self._last_errors["balance"] = error_msg
            logger.error(f"[_fetch_balance] 조회 실패: {e}", exc_info=True)

    @marks_refresh(OPEN_ORDERS_CHECKED_SINCE, "open_orders")
    async def _fetch_open_orders(self):
        try:
            from ..accno.t0425.blocks import T0425InBlock

            tr = self._accno_client.t0425(
                body=T0425InBlock(
                    chegb="2",
                    medosu="0",
                    sortgb="1",
                ),
            )
            resp = await tr.req_async()

            rsp_cd = getattr(resp, 'rsp_cd', '')
            rsp_msg = getattr(resp, 'rsp_msg', '')

            if _is_no_data_response(rsp_cd, rsp_msg):
                logger.debug(f"[_fetch_open_orders] 미체결 없음 (rsp_cd={rsp_cd})")
                self._open_orders.clear()
                self._notify_open_orders_change()
                self._last_errors.pop("open_orders", None)
                return

            if not _is_success_response(rsp_cd, rsp_msg):
                error_msg = f"[미체결 조회 실패] rsp_cd={rsp_cd}, msg={rsp_msg}"
                self._last_errors["open_orders"] = error_msg
                logger.error(f"[_fetch_open_orders] {error_msg}")
                return

            now = datetime.now()
            self._open_orders.clear()

            if resp.block:
                for item in resp.block:
                    order = KrStockOpenOrder(
                        order_no=item.ordno,
                        symbol=item.expcode,
                        order_type=item.medosu,
                        order_qty=item.qty,
                        order_price=item.price,
                        executed_qty=item.cheqty,
                        executed_price=item.cheprice,
                        remaining_qty=item.ordrem,
                        order_time=item.ordtime,
                        order_status=item.status,
                        order_method=item.hogagb,
                        last_updated=now,
                    )
                    self._open_orders[order.order_no] = order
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

        kospi_symbols: Set[str] = set()
        kosdaq_symbols: Set[str] = set()

        for symbol, pos in self._positions.items():
            if _is_kospi_market(pos.market):
                kospi_symbols.add(symbol)
            else:
                kosdaq_symbols.add(symbol)

        s3 = self._real_client.S3_()
        await self._s3_subscription_manager.sync_subscriptions(
            kospi_symbols,
            subscribe_fn=lambda s: s3.add_s3__symbols([s]),
            unsubscribe_fn=lambda s: s3.remove_s3__symbols([s]),
        )
        s3.on_s3__message(self._on_tick_received)

        k3 = self._real_client.K3_()
        await self._k3_subscription_manager.sync_subscriptions(
            kosdaq_symbols,
            subscribe_fn=lambda s: k3.add_k3__symbols([s]),
            unsubscribe_fn=lambda s: k3.remove_k3__symbols([s]),
        )
        k3.on_k3__message(self._on_tick_received)

    async def _setup_order_subscriptions(self):
        if not self._real_client:
            return

        try:
            sc1 = self._real_client.SC1()
            sc1.on_sc1_message(self._on_order_event)
        except Exception:
            pass

    async def _cleanup_subscriptions(self):
        if not self._real_client:
            return

        try:
            s3 = self._real_client.S3_()
            await self._s3_subscription_manager.clear_all(
                unsubscribe_fn=lambda s: s3.remove_s3__symbols([s])
            )
        except Exception:
            pass

        try:
            k3 = self._real_client.K3_()
            await self._k3_subscription_manager.clear_all(
                unsubscribe_fn=lambda s: k3.remove_k3__symbols([s])
            )
        except Exception:
            pass


    def _on_tick_received(self, resp):
        try:
            if not resp or not hasattr(resp, 'body') or not resp.body:
                return

            body = resp.body
            if not hasattr(body, 'shcode') or not hasattr(body, 'price'):
                return

            symbol = body.shcode
            price = int(body.price)

            self._current_prices[symbol] = price

            if symbol in self._positions:
                pos = self._positions[symbol]
                pos.current_price = price
                pos.eval_amount = price * pos.quantity
                pos.pnl_amount = pos.eval_amount - pos.buy_amount
                pos.last_updated = datetime.now()

                pnl = self._calculator.calculate_realtime_pnl(
                    symbol=symbol,
                    quantity=pos.quantity,
                    buy_price=pos.buy_price,
                    current_price=price,
                    market=pos.market,
                )
                pos.realtime_pnl = pnl
                pos.pnl_rate = float(pnl.return_rate_percent)

                self._notify_position_change()
                self._calculate_and_notify_account_pnl()

        except Exception as e:
            print(f"[KrStockAccountTracker] 틱 처리 오류: {e}")

    def _on_order_event(self, resp):
        try:
            if not resp or not hasattr(resp, 'body') or not resp.body:
                return

            order_type = getattr(resp.body, 'ordxctptncode', '')

            if order_type in ('11', '12', '13'):
                self._schedule_coroutine(self._delayed_refresh())

        except Exception as e:
            print(f"[KrStockAccountTracker] 주문 이벤트 처리 오류: {e}")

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


    def _calculate_account_pnl(self) -> KrAccountPnLInfo:
        total_buy = 0
        total_eval = 0

        for pos in self._positions.values():
            total_buy += pos.buy_amount
            total_eval += pos.eval_amount

        total_pnl = total_eval - total_buy
        pnl_rate = (
            (Decimal(str(total_pnl)) / Decimal(str(total_buy)) * 100).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )
            if total_buy > 0
            else Decimal("0")
        )

        return KrAccountPnLInfo(
            account_pnl_rate=pnl_rate,
            total_eval_amount=total_eval,
            total_buy_amount=total_buy,
            total_pnl_amount=total_pnl,
            realized_pnl=self._account_summary.get("dtsunik", 0),
            estimated_asset=self._account_summary.get("sunamt", 0),
            position_count=len(self._positions),
            last_updated=datetime.now(),
        )

    def _calculate_and_notify_account_pnl(self):
        self._account_pnl = self._calculate_account_pnl()
        self._notify_account_pnl_change()


    def on_position_change(self, callback: Callable[[Dict[str, KrStockPositionItem]], Any]):
        self._on_position_change_callbacks.append(callback)

    def on_balance_change(self, callback: Callable[[Optional[KrStockBalanceInfo]], Any]):
        self._on_balance_change_callbacks.append(callback)

    def on_open_orders_change(self, callback: Callable[[Dict[int, KrStockOpenOrder]], Any]):
        self._on_open_orders_change_callbacks.append(callback)

    def on_account_pnl_change(self, callback: Callable[[KrAccountPnLInfo], Any]):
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
                    self._schedule_coroutine(callback(self._balance))
                else:
                    callback(self._balance)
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


    def get_position_evidence(self):
        return deepcopy(self._position_evidence)

    def get_valuation_snapshot(self):
        return deepcopy(self._position_evidence["account_valuation"]) if self._position_evidence else None

    def get_positions(self) -> Dict[str, KrStockPositionItem]:
        return self._positions.copy()

    def get_position(self, symbol: str) -> Optional[KrStockPositionItem]:
        return self._positions.get(symbol)

    def get_balance(self) -> Optional[KrStockBalanceInfo]:
        return self._balance

    def get_open_orders(self) -> Dict[int, KrStockOpenOrder]:
        return self._open_orders.copy()

    def get_account_pnl(self) -> Optional[KrAccountPnLInfo]:
        return self._account_pnl

    def get_last_errors(self) -> Dict[str, str]:
        return self._last_errors.copy()

    def get_current_price(self, symbol: str) -> Optional[int]:
        return self._current_prices.get(symbol)


    async def refresh_now(self):
        await self._fetch_all_data()


    @property
    def commission_config(self) -> KrCommissionConfig:
        return self._commission_config

    def update_commission_config(self, commission_rate: Optional[Decimal] = None):
        if commission_rate is not None:
            self._commission_config.commission_rate = commission_rate
            self._calculator.update_config(self._commission_config)

    @property
    def subscribed_symbols(self) -> Set[str]:
        return (
            self._s3_subscription_manager.subscribed_symbols
            | self._k3_subscription_manager.subscribed_symbols
        )

    @property
    def is_running(self) -> bool:
        return self._is_running
