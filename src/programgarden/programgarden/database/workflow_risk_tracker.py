
import asyncio
import json
import logging
import sqlite3
import statistics
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Deque, Dict, FrozenSet, List, Optional, Set, Tuple, Union

logger = logging.getLogger(__name__)

VALID_FEATURES: Set[str] = {"hwm", "window", "events", "state"}


def _to_qty_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        d = value
    else:
        try:
            d = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            logger.warning(f"RiskTracker: 수량 변환 실패 → 0 으로 처리: {value!r}")
            return Decimal("0")

    if not d.is_finite():
        logger.warning(f"RiskTracker: 수량이 유한수가 아님 → 0 으로 처리: {value!r}")
        return Decimal("0")
    return d


def _order_key(order_no: Any) -> str:
    return str(order_no or "").strip().lstrip("0") or "0"


def _qty_changed(observed: Decimal, remembered: Decimal) -> bool:
    return float(observed) != float(remembered)


@dataclass
class HWMState:
    symbol: str
    exchange: str
    hwm_price: Decimal
    hwm_datetime: datetime
    current_price: Decimal
    drawdown_pct: Decimal
    position_qty: Decimal
    position_avg_price: Decimal
    dirty: bool = True
    origin: str = "own_order"
    avg_basis: str = "order"
    verified: bool = True
    sold_since_seen: Decimal = Decimal("0")
    sold_at: float = 0.0
    last_price_at: Optional[datetime] = None
    last_read_at: Optional[datetime] = None


ORIGIN_OWN_ORDER = "own_order"
ORIGIN_ACCOUNT = "account"


@dataclass
class HWMUpdateResult:
    symbol: str
    high_water_mark: Decimal
    current_price: Decimal
    drawdown_pct: Decimal
    hwm_updated: bool


@dataclass
class HWMValidationResult:
    symbol: str
    action: str
    reason: str
    old_hwm: Optional[Decimal] = None
    new_hwm: Optional[Decimal] = None


class WorkflowRiskTracker:

    FLUSH_INTERVAL = 30
    OWN_BUY_GRACE_S = 180
    ABSENT_CONFIRM_S = 60
    SAME_POSITION_AVG_TOL = Decimal("0.005")
    SAME_POSITION_ORDER_AVG_TOL = Decimal("0.03")
    LIVE_ROW_WINDOW_S = 300
    SELL_REFLECT_S = 120
    PRICE_WINDOW_SIZE = 300
    METRICS_CACHE_TTL = 5

    def __init__(
        self,
        db_path: str,
        job_id: str,
        product: str,
        provider: str,
        trading_mode: str,
        features: Set[str],
    ):
        self.db_path = db_path
        self.job_id = job_id
        self.product = product
        self.provider = provider
        self.trading_mode = trading_mode
        self._features: FrozenSet[str] = frozenset(features & VALID_FEATURES)


        self._hwm: Optional[Dict[str, HWMState]] = None
        self._unpriced_orders: Dict[str, List[Any]] = {}
        self._own_buy_at: Dict[str, float] = {}
        self._absent: Dict[str, Tuple[float, Any]] = {}
        self._last_seen_at: Dict[str, float] = {}
        self._row_updated_at: Dict[str, str] = {}
        if "hwm" in self._features:
            self._hwm = {}
            self._init_hwm_table()

        self._price_window: Optional[Deque[Tuple[str, Decimal, datetime]]] = None
        self._metrics_cache: Optional[Dict[str, Any]] = None
        self._metrics_cache_time: float = 0.0
        if "window" in self._features:
            self._price_window = deque(maxlen=self.PRICE_WINDOW_SIZE)
            self._metrics_cache = {}

        if "events" in self._features:
            self._init_events_table()

        if "state" in self._features:
            self._init_state_table()

        self._flush_lock = asyncio.Lock()
        self._flush_task: Optional[asyncio.Task] = None
        self._consecutive_flush_failures: int = 0

        if "hwm" in self._features:
            self._load_hwm_from_db()

        logger.debug(
            f"RiskTracker 초기화: features={set(self._features)}, "
            f"product={product}, trading_mode={trading_mode}"
        )


    def has_feature(self, feature: str) -> bool:
        return feature in self._features

    @property
    def features(self) -> FrozenSet[str]:
        return self._features


    def _ensure_db_dir(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    def _enable_wal_mode(self) -> None:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=5000")
        except Exception as e:
            logger.warning(f"RiskTracker: WAL 모드 설정 실패: {e}")

    def _init_hwm_table(self) -> None:
        self._ensure_db_dir()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS risk_high_water_mark (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT,
                    high_water_mark REAL NOT NULL,
                    hwm_datetime TEXT NOT NULL,
                    current_price REAL,
                    current_drawdown_pct REAL,
                    -- 선언은 INTEGER 지만 SQLite 의 INTEGER affinity 는 무손실일
                    -- 때만 REAL→INTEGER 로 변환하고(10.0→10, typeof 'integer')
                    -- 소수는 REAL 로 그대로 둔다(0.532·9.5 → typeof 'real').
                    -- 따라서 기존 정수 행의 저장 포맷은 유지되고 소수 수량도 손실
                    -- 없이 보존되므로 선언은 바꾸지 않는다.
                    position_qty INTEGER,
                    position_avg_price REAL,
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    updated_at TEXT NOT NULL,
                    UNIQUE(product, provider, symbol, trading_mode)
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(risk_high_water_mark)")}
            if "origin" not in columns:
                conn.execute("ALTER TABLE risk_high_water_mark "
                             "ADD COLUMN origin TEXT NOT NULL DEFAULT 'own_order'")
            if "avg_basis" not in columns:
                conn.execute("ALTER TABLE risk_high_water_mark "
                             "ADD COLUMN avg_basis TEXT NOT NULL DEFAULT 'order'")

    def _init_events_table(self) -> None:
        self._ensure_db_dir()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS risk_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'warning',
                    symbol TEXT,
                    exchange TEXT,
                    details TEXT,
                    job_id TEXT,
                    node_id TEXT,
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    created_at TEXT NOT NULL
                )
            """)

    def _init_state_table(self) -> None:
        self._ensure_db_dir()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS strategy_state (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    state_key TEXT NOT NULL,
                    state_value TEXT,
                    value_type TEXT NOT NULL DEFAULT 'string',
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    updated_at TEXT NOT NULL,
                    UNIQUE(product, provider, state_key, trading_mode)
                )
            """)


    def register_symbol(
        self,
        symbol: str,
        exchange: str,
        entry_price: float,
        qty: Union[int, float, Decimal],
        *,
        order_no: Optional[str] = None,
    ) -> None:
        if self._hwm is None:
            return

        symbol = self._norm(symbol)
        price = Decimal(str(entry_price))
        qty_dec = _to_qty_decimal(qty)
        now = datetime.now(timezone.utc)
        unpriced = not (price.is_finite() and price > 0)
        if unpriced:
            price = Decimal("0")
            if order_no and qty_dec > 0:
                self._unpriced_orders[_order_key(order_no)] = [symbol, qty_dec]
        self._own_buy_at[symbol] = time.monotonic()
        if symbol in self._absent:
            self._absent.pop(symbol, None)
            self._hwm.pop(symbol, None)

        existing = self._hwm.get(symbol)
        if existing and unpriced:
            existing.position_qty = existing.position_qty + qty_dec
            existing.dirty = True
        elif existing:
            prev_qty = existing.position_qty
            total_qty = prev_qty + qty_dec
            total_cost = existing.position_avg_price * prev_qty + price * qty_dec
            if total_qty > 0:
                existing.position_qty = total_qty
                existing.position_avg_price = total_cost / total_qty
                existing.avg_basis = "order"
                existing.dirty = True
            else:
                existing.position_qty = total_qty
                existing.dirty = True
                logger.warning(
                    f"RiskTracker: 합계 수량이 0 이하라 평단 갱신 불가 → 직전 평단 유지 "
                    f"(symbol={symbol}, 기존={prev_qty}, 추가={qty_dec}, "
                    f"합계={total_qty}, 평단={existing.position_avg_price})"
                )
        else:
            self._hwm[symbol] = HWMState(
                symbol=symbol,
                exchange=exchange,
                hwm_price=price,
                hwm_datetime=now,
                current_price=price,
                drawdown_pct=Decimal("0"),
                position_qty=qty_dec,
                position_avg_price=price,
                dirty=True,
            )

    def price_own_fill(self, order_no: str, symbol: str, quantity: Any, price: Any) -> None:
        if self._hwm is None:
            return
        entry = self._unpriced_orders.get(_order_key(order_no))
        if entry is None:
            return
        held_symbol, remaining = entry
        try:
            fill_qty = min(_to_qty_decimal(quantity), remaining)
            fill_price = Decimal(str(price))
        except (InvalidOperation, TypeError, ValueError):
            return
        state = self._hwm.get(held_symbol)
        if fill_qty <= 0 or not fill_price.is_finite() or fill_price <= 0:
            return
        entry[1] = remaining - fill_qty
        unpriced_total = sum(r for s, r in self._unpriced_orders.values() if s == held_symbol)
        if entry[1] <= 0:
            self._unpriced_orders.pop(_order_key(order_no), None)
        if state is None or state.avg_basis == "account":
            return
        priced = max(state.position_qty - unpriced_total - fill_qty, Decimal("0"))
        state.position_avg_price = (
            (state.position_avg_price * priced + fill_price * fill_qty) / (priced + fill_qty))
        state.dirty = True

    def reduce_on_own_sell(self, symbol: str, quantity: Any) -> None:
        if self._hwm is None:
            return
        state = self._hwm.get(self._norm(symbol))
        if state is None:
            return
        sold = _to_qty_decimal(quantity)
        if sold <= 0:
            return
        state.position_qty = max(state.position_qty - sold, Decimal("0"))
        state.sold_since_seen += sold
        state.sold_at = time.monotonic()
        state.dirty = True

    def unregister_symbol(self, symbol: str) -> None:
        if self._hwm is None:
            return
        symbol = self._norm(symbol)
        self._absent.pop(symbol, None)
        if self._hwm.pop(symbol, None) is not None:
            self.delete_hwm_from_db(symbol)


    def _norm(self, symbol: Any) -> str:
        from .position_reconciliation import normalized_symbol
        try:
            return normalized_symbol(str(symbol), self.product)
        except Exception:
            return str(symbol or "").strip().upper()

    def confirm_loaded_highs(self) -> None:
        if self._hwm is None:
            return
        for state in self._hwm.values():
            state.verified = True

    def is_fresh_own_buy(self, symbol: str) -> bool:
        at = self._own_buy_at.get(self._norm(symbol))
        return at is not None and time.monotonic() - at < self.OWN_BUY_GRACE_S

    def own_buy_symbols(self) -> Set[str]:
        return set(self._own_buy_at)

    def _drop_hwm(self, symbol: str, reason: str) -> HWMValidationResult:
        state = self._hwm.pop(symbol)
        self._absent.pop(symbol, None)
        self._last_seen_at.pop(symbol, None)
        self.delete_hwm_from_db(symbol)
        return HWMValidationResult(symbol=symbol, action="deleted", reason=reason, old_hwm=state.hwm_price)

    def _row_live_at_last_shutdown(self, symbol: str, latest: str) -> bool:
        written = self._row_updated_at.get(symbol)
        if not written or not latest:
            return True
        try:
            gap = (datetime.fromisoformat(latest) - datetime.fromisoformat(written)).total_seconds()
        except (TypeError, ValueError):
            return True
        return gap <= self.LIVE_ROW_WINDOW_S

    def _note_absent(self, symbol: str, read_id: Any) -> Optional[HWMValidationResult]:
        now = time.monotonic()
        mark = self._absent.get(symbol)
        if mark is None:
            self._absent[symbol] = (now, read_id)
            return None
        first_at, first_read = mark
        distinct = read_id is None or first_read is None or read_id != first_read
        if distinct and now - first_at >= self.ABSENT_CONFIRM_S:
            return self._drop_hwm(symbol, "account_long_quantity_zero")
        return None

    def sync_with_account(
        self,
        longs: Dict[str, Tuple[Decimal, Optional[Decimal], Optional[Decimal], str]],
        read_id: Any = None,
        complete: bool = True,
        own_symbols: Any = None,
    ) -> List[HWMValidationResult]:
        if self._hwm is None:
            return []
        results: List[HWMValidationResult] = []
        held = {self._norm(k): k for k in longs}
        for symbol in list(self._hwm):
            if self._norm(symbol) in held:
                self._absent.pop(symbol, None)
            elif self.is_fresh_own_buy(symbol):
                self._absent.pop(symbol, None)
            elif complete:
                dropped = self._note_absent(symbol, read_id)
                if dropped is not None:
                    results.append(dropped)
        keys = {self._norm(k): k for k in self._hwm}
        now = time.monotonic()
        for norm, symbol in held.items():
            qty, avg, cur, exchange = longs[symbol]
            qty = _to_qty_decimal(qty)
            if qty <= 0:
                continue
            avg = avg if avg is not None and avg > 0 else None
            cur = cur if cur is not None and cur > 0 else None
            key = keys.get(norm)
            state = self._hwm.get(key) if key is not None else None
            if state is not None:
                verdict = self._same_position(key, state, qty, avg)
                if verdict == "same":
                    state.verified = True
                    if (state.sold_since_seen > 0 and float(qty) > float(state.position_qty) + 1e-9
                            and now - state.sold_at < self.SELL_REFLECT_S):
                        state.sold_since_seen = min(state.sold_since_seen, qty - state.position_qty)
                        qty = state.position_qty
                    else:
                        state.sold_since_seen = Decimal("0")
                    if _qty_changed(qty, state.position_qty) or (
                            avg is not None and (avg != state.position_avg_price or state.avg_basis != "account")):
                        state.position_qty = qty
                        if avg is not None:
                            state.position_avg_price = avg
                            state.avg_basis = "account"
                        state.dirty = True
                    self._last_seen_at[key] = now
                    continue
                origin = ORIGIN_ACCOUNT if verdict == "changed" else state.origin
                reason = "not_same_position" if verdict == "changed" else "recorded_average_unknown"
                old = self._drop_hwm(key, reason)
                if cur is None:
                    results.append(old)
                    continue
                results.append(HWMValidationResult(symbol=norm, action="reset", reason=reason,
                                                   old_hwm=old.old_hwm, new_hwm=cur))
                self._hwm[norm] = HWMState(
                    symbol=norm, exchange=exchange or "", hwm_price=cur,
                    hwm_datetime=datetime.now(timezone.utc), current_price=cur, drawdown_pct=Decimal("0"),
                    position_qty=qty, position_avg_price=avg if avg is not None else cur, dirty=True,
                    origin=origin, avg_basis="account" if avg is not None else "order",
                )
                self._last_seen_at[norm] = now
                continue
            elif cur is None:
                continue
            else:
                results.append(HWMValidationResult(symbol=norm, action="new", reason="account_long_holding",
                                                   new_hwm=cur))
            try:
                own = own_symbols() if callable(own_symbols) else (own_symbols or ())
            except Exception:
                own = ()
            self._hwm[norm] = HWMState(
                symbol=norm, exchange=exchange or "", hwm_price=cur,
                hwm_datetime=datetime.now(timezone.utc), current_price=cur, drawdown_pct=Decimal("0"),
                position_qty=qty, position_avg_price=avg if avg is not None else cur, dirty=True,
                origin=ORIGIN_OWN_ORDER if norm in own else ORIGIN_ACCOUNT,
                avg_basis="account" if avg is not None else "order",
            )
            self._last_seen_at[norm] = now
        return results

    def _same_position(self, key: str, state: HWMState, qty: Decimal, avg: Optional[Decimal]) -> str:
        own_at = self._own_buy_at.get(self._norm(key))
        last_seen = self._last_seen_at.get(key)
        if own_at is not None and (last_seen is None or own_at > last_seen):
            return "same"
        if float(qty) > float(state.position_qty + state.sold_since_seen) + 1e-9:
            return "changed"
        recorded = state.position_avg_price
        if avg is None:
            return "same"
        if recorded <= 0:
            return "unknown"
        tolerance = (self.SAME_POSITION_AVG_TOL if state.avg_basis == "account"
                     else self.SAME_POSITION_ORDER_AVG_TOL)
        return "changed" if abs(avg - recorded) / recorded > tolerance else "same"

    def update_price(
        self,
        symbol: str,
        exchange: str,
        price: float,
        timestamp: Optional[datetime] = None,
    ) -> Optional[HWMUpdateResult]:
        if self._hwm is None:
            return None

        symbol = self._norm(symbol)
        ts = timestamp or datetime.now(timezone.utc)
        dec_price = Decimal(str(price))

        if self._price_window is not None:
            self._price_window.append((symbol, dec_price, ts))

        state = self._hwm.get(symbol)
        if state is None:
            return None

        state.current_price = dec_price
        state.last_price_at = datetime.now(timezone.utc)
        hwm_updated = False

        if dec_price > state.hwm_price:
            state.hwm_price = dec_price
            state.hwm_datetime = ts
            state.drawdown_pct = Decimal("0")
            hwm_updated = True
        else:
            if state.hwm_price > 0:
                dd = ((state.hwm_price - dec_price) / state.hwm_price * 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                state.drawdown_pct = dd

        state.dirty = True

        return HWMUpdateResult(
            symbol=symbol,
            high_water_mark=state.hwm_price,
            current_price=dec_price,
            drawdown_pct=state.drawdown_pct,
            hwm_updated=hwm_updated,
        )

    def get_hwm(self, symbol: str) -> Optional[HWMState]:
        if self._hwm is None:
            return None
        return self._hwm.get(self._norm(symbol))

    def get_all_hwm(self) -> Dict[str, HWMState]:
        if self._hwm is None:
            return {}
        return dict(self._hwm)

    def has_hwm_data(self) -> bool:
        if "hwm" not in self._features:
            return False
        try:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) FROM risk_high_water_mark "
                    "WHERE product=? AND provider=? AND trading_mode=?",
                    (self.product, self.provider, self.trading_mode),
                ).fetchone()
                return (row[0] or 0) > 0
        except Exception:
            return False

    def check_drawdown_threshold(self, symbol: str, threshold_pct: float) -> bool:
        if self._hwm is None:
            return False
        state = self._hwm.get(self._norm(symbol))
        if state is None or not state.verified:
            return False
        return float(state.drawdown_pct) > threshold_pct


    async def flush_to_db(self) -> int:
        if self._hwm is None:
            return 0

        async with self._flush_lock:
            dirty_items = [
                s for s in self._hwm.values() if s.dirty
            ]
            if not dirty_items:
                return 0

            now = datetime.now(timezone.utc).isoformat()

            def _write():
                with sqlite3.connect(self.db_path) as conn:
                    for s in dirty_items:
                        if self._hwm.get(s.symbol) is not s:
                            continue
                        conn.execute(
                            """
                            INSERT INTO risk_high_water_mark
                                (product, provider, symbol, exchange,
                                 high_water_mark, hwm_datetime,
                                 current_price, current_drawdown_pct,
                                 position_qty, position_avg_price,
                                 trading_mode, updated_at, origin, avg_basis)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(product, provider, symbol, trading_mode)
                            DO UPDATE SET
                                exchange=excluded.exchange,
                                high_water_mark=excluded.high_water_mark,
                                hwm_datetime=excluded.hwm_datetime,
                                current_price=excluded.current_price,
                                current_drawdown_pct=excluded.current_drawdown_pct,
                                position_qty=excluded.position_qty,
                                position_avg_price=excluded.position_avg_price,
                                updated_at=excluded.updated_at,
                                origin=excluded.origin,
                                avg_basis=excluded.avg_basis
                            """,
                            (
                                self.product, self.provider,
                                s.symbol, s.exchange,
                                float(s.hwm_price), s.hwm_datetime.isoformat(),
                                float(s.current_price), float(s.drawdown_pct),
                                float(s.position_qty), float(s.position_avg_price),
                                self.trading_mode, now, s.origin, s.avg_basis,
                            ),
                        )

            await asyncio.get_running_loop().run_in_executor(None, _write)

            for s in dirty_items:
                s.dirty = False

            logger.debug(f"RiskTracker flush: {len(dirty_items)} HWM records")
            return len(dirty_items)

    def _load_hwm_from_db(self) -> None:
        if self._hwm is None:
            return
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """
                    SELECT symbol, exchange, high_water_mark, hwm_datetime,
                           current_price, current_drawdown_pct,
                           position_qty, position_avg_price, updated_at, origin, avg_basis
                    FROM risk_high_water_mark
                    WHERE product=? AND provider=? AND trading_mode=?
                    """,
                    (self.product, self.provider, self.trading_mode),
                ).fetchall()

                renamed = []
                for row in rows:
                    key = self._norm(row["symbol"])
                    if row["symbol"] != key:
                        renamed.append(row["symbol"])
                    seen = self._row_updated_at.get(key)
                    if seen is not None and seen >= (row["updated_at"] or ""):
                        continue
                    self._hwm[key] = HWMState(
                        symbol=key,
                        exchange=row["exchange"] or "",
                        hwm_price=Decimal(str(row["high_water_mark"])),
                        hwm_datetime=datetime.fromisoformat(row["hwm_datetime"]),
                        current_price=Decimal(str(row["current_price"] or row["high_water_mark"])),
                        drawdown_pct=Decimal(str(row["current_drawdown_pct"] or 0)),
                        position_qty=_to_qty_decimal(row["position_qty"] or 0),
                        position_avg_price=Decimal(str(row["position_avg_price"] or 0)),
                        dirty=row["symbol"] != key,
                        origin=row["origin"] or ORIGIN_OWN_ORDER,
                        avg_basis=row["avg_basis"] or "order",
                        verified=False,
                    )
                    self._row_updated_at[key] = row["updated_at"] or ""
                for raw in renamed:
                    conn.execute("DELETE FROM risk_high_water_mark WHERE product=? AND provider=? "
                                 "AND symbol=? AND trading_mode=?",
                                 (self.product, self.provider, raw, self.trading_mode))

                if rows:
                    logger.debug(f"RiskTracker: DB에서 {len(rows)}개 HWM 복원")
        except sqlite3.OperationalError:
            pass

    def validate_hwm_on_restart(
        self,
        position_tracker: Any,
        account_long_quantities: Optional[Dict[str, Decimal]] = None,
        *,
        account_basis: bool = False,
    ) -> List[HWMValidationResult]:
        if self._hwm is None:
            return []
        if account_basis:
            results_ab: List[HWMValidationResult] = []
            held = (None if account_long_quantities is None else
                    {self._norm(k): _to_qty_decimal(v) for k, v in account_long_quantities.items()})
            latest = max((u for u in self._row_updated_at.values() if u), default="")
            for symbol in list(self._hwm):
                if not self._row_live_at_last_shutdown(symbol, latest):
                    results_ab.append(self._drop_hwm(symbol, "not_live_at_last_shutdown"))
                    continue
                state = self._hwm[symbol]
                if held is not None:
                    qty = held.get(self._norm(symbol), Decimal("0"))
                    if qty <= 0:
                        self._note_absent(symbol, "start_check")
                        results_ab.append(HWMValidationResult(symbol=symbol, action="kept",
                                                              reason="account_absent_pending_confirmation"))
                        continue
                    if float(qty) > float(state.position_qty) + 1e-9:
                        results_ab.append(self._drop_hwm(symbol, "not_same_position"))
                        continue
                    if _qty_changed(qty, state.position_qty):
                        state.position_qty = qty
                        state.dirty = True
                results_ab.append(HWMValidationResult(
                    symbol=symbol, action="kept",
                    reason="account_holds_pending_confirmation" if held is not None else "account_not_read_yet"))
            try:
                lots = position_tracker.get_workflow_positions() or {}
            except Exception:
                lots = {}
            keys = {self._norm(k) for k in self._hwm}
            for symbol, pos in (lots.items() if isinstance(lots, dict) else ()):
                norm = self._norm(symbol)
                if norm in keys or (held is not None and held.get(norm, Decimal("0")) <= 0):
                    continue
                lot_qty = _to_qty_decimal(getattr(pos, "quantity", 0) or 0)
                if lot_qty <= 0:
                    continue
                lot_avg = Decimal(str(getattr(pos, "avg_price", 0) or 0))
                self._hwm[norm] = HWMState(
                    symbol=norm, exchange=getattr(pos, "exchange", "") or "", hwm_price=Decimal("0"),
                    hwm_datetime=datetime.now(timezone.utc), current_price=Decimal("0"),
                    drawdown_pct=Decimal("0"), position_qty=lot_qty, position_avg_price=lot_avg,
                    dirty=True, origin=ORIGIN_OWN_ORDER, avg_basis="order",
                )
                results_ab.append(HWMValidationResult(symbol=norm, action="new",
                                                      reason="own_lot_pending_first_price"))
            return results_ab

        results: List[HWMValidationResult] = []

        try:
            positions = position_tracker.get_workflow_positions()
        except Exception:
            positions = {}

        pos_map: Dict[str, Any] = {}
        if isinstance(positions, dict):
            pos_map = {self._norm(k): v for k, v in positions.items()}
        elif isinstance(positions, list):
            for p in positions:
                sym = getattr(p, "symbol", None) or (p.get("symbol") if isinstance(p, dict) else None)
                if sym:
                    pos_map[self._norm(sym)] = p

        symbols_to_delete = []
        for symbol, state in self._hwm.items():
            if symbol not in pos_map:
                symbols_to_delete.append(symbol)
                results.append(HWMValidationResult(
                    symbol=symbol,
                    action="deleted",
                    reason="포지션 없음 (청산됨)",
                    old_hwm=state.hwm_price,
                ))
            else:
                pos = pos_map[symbol]
                pos_qty = _to_qty_decimal(
                    getattr(pos, "quantity", None) or (pos.get("quantity") if isinstance(pos, dict) else 0) or 0
                )
                pos_avg = getattr(pos, "avg_price", None) or (pos.get("avg_price") if isinstance(pos, dict) else 0) or 0

                if _qty_changed(pos_qty, state.position_qty) or abs(float(pos_avg) - float(state.position_avg_price)) > 0.01:
                    old_hwm = state.hwm_price
                    state.position_qty = pos_qty
                    state.position_avg_price = Decimal(str(pos_avg))
                    state.hwm_price = Decimal("0")
                    state.current_price = Decimal("0")
                    state.hwm_datetime = datetime.now(timezone.utc)
                    state.drawdown_pct = Decimal("0")
                    state.dirty = True
                    results.append(HWMValidationResult(
                        symbol=symbol,
                        action="reset",
                        reason=f"수량/평단 변동 (qty={pos_qty}, avg={pos_avg})",
                        old_hwm=old_hwm,
                        new_hwm=state.hwm_price,
                    ))
                else:
                    results.append(HWMValidationResult(
                        symbol=symbol,
                        action="kept",
                        reason="동일 포지션",
                    ))

        for s in symbols_to_delete:
            del self._hwm[s]

        for symbol, pos in pos_map.items():
            if symbol not in self._hwm:
                pos_qty = _to_qty_decimal(
                    getattr(pos, "quantity", None) or (pos.get("quantity") if isinstance(pos, dict) else 0) or 0
                )
                pos_avg = getattr(pos, "avg_price", None) or (pos.get("avg_price") if isinstance(pos, dict) else 0) or 0
                exchange = getattr(pos, "exchange", None) or (pos.get("exchange") if isinstance(pos, dict) else "") or ""

                if pos_qty > 0:
                    avg_dec = Decimal(str(pos_avg))
                    self._hwm[symbol] = HWMState(
                        symbol=symbol,
                        exchange=exchange,
                        hwm_price=Decimal("0"),
                        hwm_datetime=datetime.now(timezone.utc),
                        current_price=Decimal("0"),
                        drawdown_pct=Decimal("0"),
                        position_qty=pos_qty,
                        position_avg_price=avg_dec,
                        dirty=True,
                    )
                    results.append(HWMValidationResult(
                        symbol=symbol,
                        action="new",
                        reason="신규 포지션",
                        new_hwm=None,
                    ))

        for state in self._hwm.values():
            state.verified = True
        return results


    def add_tick(self, symbol: str, price: float, timestamp: Optional[datetime] = None) -> None:
        if self._price_window is None:
            return
        ts = timestamp or datetime.now(timezone.utc)
        self._price_window.append((self._norm(symbol), Decimal(str(price)), ts))

    def get_volatility(self, symbol: str) -> Optional[Decimal]:
        if self._price_window is None:
            return None

        symbol = self._norm(symbol)
        prices = [float(p) for s, p, t in self._price_window if s == symbol]
        if len(prices) < 30:
            return None

        try:
            stdev = statistics.stdev(prices)
            mean = statistics.mean(prices)
            if mean == 0:
                return Decimal("0")
            cv = (stdev / mean * 100)
            return Decimal(str(cv)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except statistics.StatisticsError:
            return None

    def get_max_drawdown_window(self, symbol: Optional[str] = None) -> Optional[Decimal]:
        if self._price_window is None:
            return None

        prices = [
            float(p)
            for s, p, t in self._price_window
            if symbol is None or s == self._norm(symbol)
        ]
        if len(prices) < 2:
            return None

        peak = prices[0]
        max_dd = 0.0
        for p in prices:
            if p > peak:
                peak = p
            dd = (peak - p) / peak * 100 if peak > 0 else 0
            if dd > max_dd:
                max_dd = dd

        return Decimal(str(max_dd)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def get_tick_count(self, symbol: str, seconds: int = 60) -> int:
        if self._price_window is None:
            return 0

        cutoff = datetime.now(timezone.utc)
        count = 0
        for s, p, t in reversed(self._price_window):
            if (cutoff - t).total_seconds() > seconds:
                break
            if s == self._norm(symbol):
                count += 1
        return count


    def record_risk_event(
        self,
        event_type: str,
        severity: str = "warning",
        symbol: Optional[str] = None,
        exchange: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        node_id: Optional[str] = None,
    ) -> Optional[int]:
        if "events" not in self._features:
            return None

        now = datetime.now(timezone.utc).isoformat()
        details_json = json.dumps(details, default=str) if details else None

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO risk_events
                        (product, provider, event_type, severity,
                         symbol, exchange, details, job_id, node_id,
                         trading_mode, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self.product, self.provider,
                        event_type, severity,
                        symbol, exchange, details_json,
                        self.job_id, node_id,
                        self.trading_mode, now,
                    ),
                )
                return cursor.lastrowid
        except Exception as e:
            logger.error(f"RiskTracker: 이벤트 기록 실패: {e}")
            return None

    def get_risk_events(
        self,
        event_type: Optional[str] = None,
        symbol: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        if "events" not in self._features:
            return []

        try:
            conditions = [
                "product=?", "provider=?", "trading_mode=?"
            ]
            params: list = [self.product, self.provider, self.trading_mode]

            if event_type:
                conditions.append("event_type=?")
                params.append(event_type)
            if symbol:
                conditions.append("symbol=?")
                params.append(symbol)

            where = " AND ".join(conditions)
            params.append(limit)

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    f"SELECT * FROM risk_events WHERE {where} "
                    f"ORDER BY created_at DESC LIMIT ?",
                    params,
                ).fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

    def get_risk_event_count(
        self,
        event_type: Optional[str] = None,
        since: Optional[str] = None,
    ) -> int:
        if "events" not in self._features:
            return 0

        try:
            conditions = ["product=?", "provider=?", "trading_mode=?"]
            params: list = [self.product, self.provider, self.trading_mode]

            if event_type:
                conditions.append("event_type=?")
                params.append(event_type)
            if since:
                conditions.append("created_at>=?")
                params.append(since)

            where = " AND ".join(conditions)

            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    f"SELECT COUNT(*) FROM risk_events WHERE {where}",
                    params,
                ).fetchone()
                return row[0] or 0
        except Exception:
            return 0


    def save_state(self, key: str, value: Any) -> bool:
        if "state" not in self._features:
            return False

        now = datetime.now(timezone.utc).isoformat()
        value_type, serialized = self._serialize_state_value(value)

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO strategy_state
                        (product, provider, state_key, state_value,
                         value_type, trading_mode, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(product, provider, state_key, trading_mode)
                    DO UPDATE SET
                        state_value=excluded.state_value,
                        value_type=excluded.value_type,
                        updated_at=excluded.updated_at
                    """,
                    (
                        self.product, self.provider,
                        key, serialized, value_type,
                        self.trading_mode, now,
                    ),
                )
            return True
        except Exception as e:
            logger.error(f"RiskTracker: 상태 저장 실패 ({key}): {e}")
            return False

    def load_state(self, key: str, default: Any = None) -> Any:
        if "state" not in self._features:
            return default

        try:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    """
                    SELECT state_value, value_type FROM strategy_state
                    WHERE product=? AND provider=? AND state_key=?
                      AND trading_mode=?
                    """,
                    (self.product, self.provider, key, self.trading_mode),
                ).fetchone()

                if row is None:
                    return default
                return self._deserialize_state_value(row[0], row[1])
        except Exception:
            return default

    def load_states(self, prefix: str) -> Dict[str, Any]:
        if "state" not in self._features:
            return {}

        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    """
                    SELECT state_key, state_value, value_type FROM strategy_state
                    WHERE product=? AND provider=? AND state_key LIKE ?
                      AND trading_mode=?
                    """,
                    (self.product, self.provider, f"{prefix}%", self.trading_mode),
                ).fetchall()

                return {
                    row[0]: self._deserialize_state_value(row[1], row[2])
                    for row in rows
                }
        except Exception:
            return {}

    def delete_state(self, key: str) -> bool:
        if "state" not in self._features:
            return False

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    """
                    DELETE FROM strategy_state
                    WHERE product=? AND provider=? AND state_key=?
                      AND trading_mode=?
                    """,
                    (self.product, self.provider, key, self.trading_mode),
                )
                return cursor.rowcount > 0
        except Exception:
            return False

    def delete_states(self, prefix: str) -> int:
        if "state" not in self._features:
            return 0

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    """
                    DELETE FROM strategy_state
                    WHERE product=? AND provider=? AND state_key LIKE ?
                      AND trading_mode=?
                    """,
                    (self.product, self.provider, f"{prefix}%", self.trading_mode),
                )
                return cursor.rowcount
        except Exception:
            return 0

    def save_snapshot(self, namespace: str, data: Dict[str, Any]) -> bool:
        if "state" not in self._features:
            return False

        success = True
        for k, v in data.items():
            if not self.save_state(f"{namespace}.{k}", v):
                success = False
        return success

    def load_snapshot(self, namespace: str) -> Dict[str, Any]:
        raw = self.load_states(f"{namespace}.")
        prefix_len = len(f"{namespace}.")
        return {k[prefix_len:]: v for k, v in raw.items()}


    @staticmethod
    def _serialize_state_value(value: Any) -> Tuple[str, str]:
        if isinstance(value, bool):
            return "bool", str(value)
        if isinstance(value, int):
            return "int", str(value)
        if isinstance(value, float):
            return "float", str(value)
        if isinstance(value, Decimal):
            return "decimal", str(value)
        if isinstance(value, (dict, list)):
            return "json", json.dumps(value, default=str)
        return "string", str(value)

    @staticmethod
    def _deserialize_state_value(serialized: Optional[str], value_type: str) -> Any:
        if serialized is None:
            return None

        if value_type == "bool":
            return serialized == "True"
        if value_type == "int":
            return int(serialized)
        if value_type == "float":
            return float(serialized)
        if value_type == "decimal":
            return Decimal(serialized)
        if value_type == "json":
            return json.loads(serialized)
        return serialized


    def start_flush_loop(self) -> None:
        if "hwm" not in self._features:
            return
        if self._flush_task is not None:
            return

        self._flush_task = asyncio.ensure_future(self._flush_loop())
        logger.debug("RiskTracker: flush loop 시작")

    async def _flush_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.FLUSH_INTERVAL)
                try:
                    count = await self.flush_to_db()
                    if count > 0:
                        self._consecutive_flush_failures = 0
                except Exception as e:
                    self._consecutive_flush_failures += 1
                    if self._consecutive_flush_failures >= 3:
                        logger.critical(
                            f"RiskTracker flush 연속 {self._consecutive_flush_failures}회 실패 "
                            f"- HWM 데이터 손실 위험: {e}"
                        )
                        try:
                            self._flush_to_db_sync()
                            self._consecutive_flush_failures = 0
                            logger.info("RiskTracker: sync fallback flush 성공")
                        except Exception as fe:
                            logger.critical(f"RiskTracker: sync fallback flush도 실패: {fe}")
                    else:
                        logger.error(f"RiskTracker flush 오류 ({self._consecutive_flush_failures}회): {e}")
        except asyncio.CancelledError:
            pass

    def _flush_to_db_sync(self) -> int:
        if self._hwm is None:
            return 0

        dirty_items = [s for s in self._hwm.values() if s.dirty]
        if not dirty_items:
            return 0

        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            for s in dirty_items:
                conn.execute(
                    """
                    INSERT INTO risk_high_water_mark
                        (product, provider, symbol, exchange,
                         high_water_mark, hwm_datetime,
                         current_price, current_drawdown_pct,
                         position_qty, position_avg_price,
                         trading_mode, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(product, provider, symbol, trading_mode)
                    DO UPDATE SET
                        exchange=excluded.exchange,
                        high_water_mark=excluded.high_water_mark,
                        hwm_datetime=excluded.hwm_datetime,
                        current_price=excluded.current_price,
                        current_drawdown_pct=excluded.current_drawdown_pct,
                        position_qty=excluded.position_qty,
                        position_avg_price=excluded.position_avg_price,
                        updated_at=excluded.updated_at
                    """,
                    (
                        self.product, self.provider,
                        s.symbol, s.exchange,
                        float(s.hwm_price), s.hwm_datetime.isoformat(),
                        float(s.current_price), float(s.drawdown_pct),
                        float(s.position_qty), float(s.position_avg_price),
                        self.trading_mode, now,
                    ),
                )

        for s in dirty_items:
            s.dirty = False
        return len(dirty_items)

    async def stop_flush_loop(self) -> None:
        if self._flush_task is not None:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
            self._flush_task = None

        try:
            await self.flush_to_db()
        except Exception as e:
            logger.error(f"RiskTracker 최종 flush 오류: {e}")

        logger.debug("RiskTracker: flush loop 종료")


    def delete_hwm_from_db(self, symbol: str) -> None:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    DELETE FROM risk_high_water_mark
                    WHERE product=? AND provider=? AND symbol IN (?, ?)
                      AND trading_mode=?
                    """,
                    (self.product, self.provider, symbol, self._norm(symbol), self.trading_mode),
                )
        except Exception as e:
            logger.error(f"RiskTracker: DB HWM 삭제 실패 ({symbol}): {e}")
