
import sqlite3
import asyncio
import logging
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Any, Tuple, Callable, Awaitable
from pathlib import Path

logger = logging.getLogger(__name__)

_MULT_MIN_REL_GAP = Decimal("0.001")
_MULT_MIN = Decimal("0.5")
_MULT_MAX = Decimal("10000")
_MULT_INT_SNAP_REL = Decimal("0.02")

_WIDENED_MATCH_MAX_GAP = timedelta(hours=12)


@dataclass
class PositionInfo:
    symbol: str
    exchange: str
    quantity: Decimal
    avg_price: Decimal
    classification: str


@dataclass
class LotInfo:
    id: int
    symbol: str
    exchange: str
    fill_datetime: str
    buy_price: Decimal
    original_qty: int
    remaining_qty: int
    classification: str


@dataclass
class AnomalyResult:
    pattern: str
    symbol: str
    description: str
    severity: int


@dataclass
class PendingFill:
    order_no: str
    order_date: str
    symbol: str
    exchange: str
    side: str
    quantity: int
    price: float
    fill_time: str
    commda_code: str
    received_at: datetime
    execution_id: Optional[str | int] = None
    account_avg_price: Optional[float] = None
    currency: Optional[str] = None
    currency_conflict: bool = False


class ExecutionIdentityError(ValueError):
    """"""


class ExecutionIdentityConflictError(ValueError):
    """"""


MEDIA_CODES_HUMAN = frozenset({"85", "60", "22", "23", "50", "00", "51", "03"})
MEDIA_CODES_API = frozenset({"40", "41", "43"})


def media_channel(commda_code: str | None) -> str:
    code = str(commda_code or "").strip()
    if not code:
        return "unknown"
    if code in MEDIA_CODES_HUMAN:
        return "human"
    if code in MEDIA_CODES_API:
        return "api"
    return "other"


class WorkflowPositionTracker:
    
    FILL_BUFFER_TIMEOUT = 2.0
    
    def __init__(
        self,
        db_path: str,
        job_id: str,
        broker_node_id: str,
        product: str = "overseas_stock",
        provider: str = "ls",
        trading_mode: str = "live",
        execution_key: Optional[str] = None,
    ):
        self.db_path = db_path
        self.job_id = job_id
        self.broker_node_id = broker_node_id
        self.product = product
        self.provider = provider
        self.trading_mode = trading_mode
        self.execution_key = execution_key

        self.fill_revision = 0

        self._pending_fills: Dict[int, PendingFill] = {}
        self._next_pending_fill = 0
        self._buffer_lock = asyncio.Lock()

        self._multiplier_cache: Dict[str, Decimal] = {}

        self._on_fill_classified: Optional[
            Callable[["PendingFill", str], Awaitable[None]]
        ] = None

        self._init_db()

    def set_fill_classified_callback(
        self,
        callback: Optional[Callable[["PendingFill", str], Awaitable[None]]],
    ) -> None:
        self._on_fill_classified = callback

    def lookup_order_identity(
        self,
        order_no: str,
        order_date: str,
        *,
        symbol: Optional[str] = None,
        side: Optional[str] = None,
        commda_code: Optional[str] = None,
        received_at: Optional[datetime] = None,
        quantity: Optional[float] = None,
    ) -> Optional[Tuple[Optional[str], Optional[str]]]:
        try:
            if (symbol is None or side is None or commda_code is None
                    or received_at is None or quantity is None):
                recorded = self._recorded_fill_identity(order_no, order_date)
                if recorded is not None:
                    if symbol is None:
                        symbol = recorded[0]
                    if side is None:
                        side = recorded[1]
                    if commda_code is None:
                        commda_code = recorded[2]
                    if received_at is None:
                        received_at = recorded[3]
                    if quantity is None:
                        quantity = recorded[4]
            match = self._match_workflow_order(
                order_no, order_date, mode="exact_or_normalized",
                symbol=symbol, side=side,
                commda_code=commda_code, received_at=received_at,
                quantity=quantity,
            )
        except Exception as e:
            logger.warning(f"lookup_order_identity failed: {e}")
            return None
        if match is None:
            return None
        _matched_date, job_id, node_id = match
        return (job_id, node_id)

    def _recorded_fill_identity(
        self, order_no: str, order_date: str
    ) -> Optional[Tuple[Optional[str], Optional[str], Optional[str], Optional[datetime],
                        Optional[float]]]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT symbol, side, commda_code, created_at, quantity FROM trade_history
                WHERE product = ? AND provider = ? AND trading_mode = ?
                  AND order_date = ? AND order_no = ?
                ORDER BY id DESC LIMIT 1
                """,
                (self.product, self.provider, self.trading_mode, order_date, order_no),
            ).fetchone()
        if row is None:
            return None
        return (row[0], row[1], row[2], self._parse_recorded_timestamp(row[3]), row[4])
    
    def _init_db(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.cursor()

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS execution_storage_identity (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    execution_key TEXT NOT NULL,
                    product TEXT NOT NULL, provider TEXT NOT NULL, trading_mode TEXT NOT NULL
                )
            """)
            identity = cursor.execute("SELECT execution_key,product,provider,trading_mode FROM execution_storage_identity WHERE singleton=1").fetchone()
            expected_identity = (self.execution_key, self.product, self.provider, self.trading_mode)
            if identity is not None and identity != expected_identity:
                raise ValueError("Execution storage identity does not match this runtime")
            if self.execution_key is not None and identity is None:
                from .db_naming import engine_db_filename
                engine_db_filename(workflow_id="", job_id="", execution_key=self.execution_key)
                for table in ("workflow_orders", "workflow_position_lots", "trade_history"):
                    exists = cursor.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                    ).fetchone()
                    if not exists:
                        continue
                    columns = {row[1] for row in cursor.execute(f"PRAGMA table_info({table})")}
                    if not {"product", "provider", "trading_mode"}.issubset(columns):
                        raise ValueError("Legacy ledger scope cannot be verified")
                    scopes = cursor.execute(
                        f"SELECT DISTINCT product, provider, trading_mode FROM {table}"
                    ).fetchall()
                    if any(scope != expected_identity[1:] for scope in scopes):
                        raise ValueError("Legacy ledger contains a different product or trading mode")
                cursor.execute("INSERT INTO execution_storage_identity VALUES (1, ?, ?, ?, ?)", expected_identity)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS workflow_orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    order_no TEXT NOT NULL,
                    order_date TEXT NOT NULL,
                    symbol TEXT,
                    exchange TEXT,
                    side TEXT,
                    quantity INTEGER,
                    price REAL,
                    job_id TEXT,
                    node_id TEXT,
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    created_at TEXT,
                    UNIQUE(order_no, order_date)
                )
            """)
            order_columns = {row[1] for row in cursor.execute("PRAGMA table_info(workflow_orders)")}
            for column in ("broker_order_date", "price_type", "placed_at"):
                if column not in order_columns:
                    cursor.execute(f"ALTER TABLE workflow_orders ADD COLUMN {column} TEXT")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS workflow_position_lots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT,
                    fill_datetime TEXT,
                    buy_price REAL,
                    original_qty INTEGER,
                    remaining_qty INTEGER,
                    classification TEXT,
                    order_no TEXT,
                    order_date TEXT,
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    created_at TEXT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trade_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    order_no TEXT,
                    order_date TEXT,
                    symbol TEXT,
                    exchange TEXT,
                    side TEXT,
                    quantity INTEGER,
                    price REAL,
                    fill_datetime TEXT,
                    classification TEXT,
                    commda_code TEXT,
                    realized_pnl REAL,
                    trading_mode TEXT NOT NULL DEFAULT 'live',
                    created_at TEXT,
                    execution_id TEXT,
                    normalized_order_no TEXT,
                    execution_payload TEXT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS broker_metadata (
                    product TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    paper_trading INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (product, provider)
                )
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lots_fifo_v2 ON workflow_position_lots(trading_mode, symbol, fill_datetime)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_lookup_v2 ON workflow_orders(trading_mode, order_no, order_date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lots_remaining_v2 ON workflow_position_lots(trading_mode, symbol, remaining_qty)")

            columns = {row[1] for row in cursor.execute("PRAGMA table_info(trade_history)")}
            for column in ("execution_id", "normalized_order_no", "execution_payload"):
                if column not in columns:
                    cursor.execute(f"ALTER TABLE trade_history ADD COLUMN {column} TEXT")
            if "currency" not in columns:
                cursor.execute("ALTER TABLE trade_history ADD COLUMN currency TEXT")
            if "currency_conflict" not in columns:
                cursor.execute(
                    "ALTER TABLE trade_history ADD COLUMN currency_conflict INTEGER NOT NULL DEFAULT 0"
                )
            for column, coltype in (("unmatched_qty", "REAL"),
                                    ("estimate_basis_price", "REAL"),
                                    ("estimate_source", "TEXT"),
                                    ("estimated_pnl", "REAL")):
                if column not in columns:
                    cursor.execute(f"ALTER TABLE trade_history ADD COLUMN {column} {coltype}")
            cursor.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uq_trade_history_execution_v1
                ON trade_history(product, provider, trading_mode, order_date,
                                 normalized_order_no, execution_id)
                WHERE execution_id IS NOT NULL
            """)

            from .order_recovery import initialize_recovery
            initialize_recovery(conn)
            conn.commit()

    def update_trading_mode(self, trading_mode: str) -> None:
        paper_trading_int = 1 if trading_mode == "paper" else 0
        identifier = f"{self.product}/{self.provider}"

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT paper_trading FROM broker_metadata
                WHERE product = ? AND provider = ?
            """, (self.product, self.provider))

            row = cursor.fetchone()

            if row is None:
                cursor.execute("""
                    INSERT INTO broker_metadata (product, provider, paper_trading, updated_at)
                    VALUES (?, ?, ?, ?)
                """, (self.product, self.provider, paper_trading_int, datetime.now().isoformat()))
                conn.commit()
                mode_label = "모의투자" if trading_mode == "paper" else "실전투자"
                logger.debug(f"[{identifier}] Initial trading mode: {mode_label}")
                return

            prev_paper_trading = row[0]

            if prev_paper_trading != paper_trading_int:
                prev_mode = "모의투자" if prev_paper_trading == 1 else "실전투자"
                new_mode = "모의투자" if trading_mode == "paper" else "실전투자"

                cursor.execute("""
                    UPDATE broker_metadata
                    SET paper_trading = ?, updated_at = ?
                    WHERE product = ? AND provider = ?
                """, (paper_trading_int, datetime.now().isoformat(), self.product, self.provider))
                conn.commit()

                logger.info(f"[{identifier}] 거래 모드 전환: {prev_mode} → {new_mode} (데이터 보존)")

    def record_order(
        self,
        order_no: str,
        order_date: str,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        job_id: str,
        node_id: str,
        price_type: Optional[str] = None,
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR IGNORE INTO workflow_orders
                (product, provider, order_no, order_date, symbol, exchange, side, quantity, price, job_id, node_id, trading_mode, created_at,
                 price_type, placed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                self.product, self.provider,
                order_no, order_date, symbol, exchange, side, quantity, price,
                job_id, node_id, self.trading_mode, datetime.now().isoformat(),
                price_type, datetime.now(timezone.utc).isoformat(),
            ))
            conn.commit()
        
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(self._process_buffered_fill(order_no, order_date))
        except RuntimeError:
            pass
        else:
            task.add_done_callback(self._log_buffered_fill_task_error)
        
        logger.debug(f"Recorded workflow order: {order_no} ({symbol} {side} {quantity}@{price})")
    
    @staticmethod
    def _log_buffered_fill_task_error(task: "asyncio.Task") -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "Buffered-fill processing task failed after record_order: %r",
                error, exc_info=error,
            )

    async def _process_buffered_fill(self, order_no: str, order_date: str) -> None:
        notifications: list = []
        async with self._buffer_lock:
            for key, fill in list(self._pending_fills.items()):
                same_date = fill.order_date == order_date
                if not same_date and order_date not in self._order_date_window(fill.order_date):
                    continue
                matches = fill.order_no == order_no
                if self._normalize_identifier(fill.execution_id) is not None:
                    matches = self._normalize_identifier(fill.order_no) == self._normalize_identifier(order_no)
                if not matches:
                    continue
                if not same_date and not self._is_workflow_fill(fill):
                    continue
                await self._process_fill_internal(fill, "workflow", notifications)
                self._pending_fills.pop(key)
        await self._emit_fill_notifications(notifications)
    
    async def record_fill(
        self,
        order_no: str,
        order_date: str,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        fill_time: str,
        commda_code: str,
        *,
        execution_id: Optional[str | int] = None,
        account_avg_price: Optional[float] = None,
        currency: Optional[str] = None,
    ) -> str:
        fill = PendingFill(
            order_no=order_no, order_date=order_date, symbol=symbol,
            exchange=exchange, side=side, quantity=quantity, price=price,
            fill_time=fill_time, commda_code=commda_code, received_at=datetime.now(),
            execution_id=execution_id, account_avg_price=account_avg_price,
            currency=self._currency_code(currency),
        )
        identity = self._execution_key(fill)
        notifications: list = []
        result: Optional[str] = None
        async with self._buffer_lock:
            if identity is not None:
                for pending in self._pending_fills.values():
                    if self._execution_key(pending) == identity:
                        self._assert_same_execution(pending, fill)
                        return "pending"
                with sqlite3.connect(self.db_path) as conn:
                    previous = self._find_execution(conn.cursor(), fill)
                if previous is not None:
                    return previous

            if self._is_workflow_fill(fill):
                result = await self._process_fill_internal(fill, "workflow", notifications)
            else:
                channel = media_channel(commda_code)
                if channel == "human":
                    result = await self._process_fill_internal(fill, "manual", notifications)
                elif channel == "other":
                    logger.info("Unlisted media code %r on fill %s/%s — classified other",
                                commda_code, order_date, order_no)
                    result = await self._process_fill_internal(fill, "other", notifications)
                else:
                    self._next_pending_fill += 1
                    key = self._next_pending_fill
                    self._pending_fills[key] = fill
        if result is not None:
            await self._emit_fill_notifications(notifications)
            return result
        asyncio.create_task(self._process_timeout_fill(key))
        logger.debug(f"Buffered fill (waiting for order): {key}")
        return "pending"

    async def _process_timeout_fill(self, key: int) -> None:
        await asyncio.sleep(self.FILL_BUFFER_TIMEOUT)
        notifications: list = []
        async with self._buffer_lock:
            if key in self._pending_fills:
                fill = self._pending_fills[key]
                classification = "workflow" if self._is_workflow_fill(fill) else "unknown_api"
                if classification == "unknown_api":
                    logger.warning("Fill expired before its order was recorded; classifying as unknown_api")
                await self._process_fill_internal(fill, classification, notifications)
                self._pending_fills.pop(key)
        await self._emit_fill_notifications(notifications)

    @staticmethod
    def _normalize_identifier(value: Optional[str | int]) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ExecutionIdentityError("Execution/order identity must be a string or integer")
        text = str(value).strip()
        if not text:
            return None
        if re.fullmatch(r"[0-9]+", text):
            return text.lstrip("0") or None
        if re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", text):
            raise ExecutionIdentityError("Numeric execution/order identity must be a positive integer")
        return text

    def _execution_key(self, fill: PendingFill) -> Optional[Tuple[str, ...]]:
        execution_id = self._normalize_identifier(fill.execution_id)
        if execution_id is None:
            return None
        order_no = self._normalize_identifier(fill.order_no)
        if order_no is None or not fill.order_date:
            raise ExecutionIdentityError("Explicit execution identity requires an order number and date")
        return (self.product, self.provider, self.trading_mode, fill.order_date, order_no, execution_id)

    @staticmethod
    def _execution_facts(fill: PendingFill) -> Dict[str, Any]:
        quantity, price = Decimal(str(fill.quantity)), Decimal(str(fill.price))
        if not quantity.is_finite() or not price.is_finite():
            raise ValueError("Explicit execution quantity and price must be finite")
        return {
            "symbol": fill.symbol, "exchange": fill.exchange, "side": fill.side,
            "quantity": quantity, "price": price, "fill_time": fill.fill_time,
            "commda_code": fill.commda_code,
        }

    @staticmethod
    def _currency_code(value: Any) -> Optional[str]:
        if not isinstance(value, str):
            return None
        value = value.strip().upper()
        return value if re.fullmatch(r"[A-Z]{3}", value) else None

    async def annotate_fill_currency(self, *, currency: str, **fill_kwargs: Any) -> bool:
        unit = self._currency_code(currency)
        if unit is None or self.product != "overseas_stock":
            return False
        fill = PendingFill(**fill_kwargs, received_at=datetime.now(), currency=unit)
        identity = self._execution_key(fill)
        if identity is None:
            return False
        changed = False
        async with self._buffer_lock:
            for pending in self._pending_fills.values():
                if self._execution_key(pending) == identity:
                    self._assert_same_execution(pending, fill)
                    if pending.currency_conflict or pending.currency == unit:
                        return False
                    pending.currency_conflict = pending.currency is not None
                    pending.currency = None if pending.currency_conflict else unit
                    return True
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                cursor = conn.cursor()
                if self._find_execution(cursor, fill) is None:
                    return False
                where = """product=? AND provider=? AND trading_mode=? AND order_date=?
                    AND normalized_order_no=? AND execution_id=?"""
                stored, conflict = cursor.execute(
                    f"SELECT currency, currency_conflict FROM trade_history WHERE {where}", identity
                ).fetchone()
                if not conflict and stored != unit:
                    cursor.execute(
                        f"UPDATE trade_history SET currency=?, currency_conflict=? WHERE {where}",
                        (unit if stored is None else None, int(stored is not None), *identity),
                    )
                    changed = True
            if changed:
                self.fill_revision += 1
        return changed

    def _assert_same_execution(self, previous: PendingFill, fill: PendingFill) -> None:
        if self._execution_facts(previous) != self._execution_facts(fill):
            raise ExecutionIdentityConflictError("Conflicting fill facts for an existing execution identity")

    def _find_execution(self, cursor: sqlite3.Cursor, fill: PendingFill) -> Optional[str]:
        identity = self._execution_key(fill)
        if identity is None:
            return None
        facts = self._execution_facts(fill)
        cursor.execute("""
            SELECT classification, execution_payload FROM trade_history
            WHERE product = ? AND provider = ? AND trading_mode = ?
              AND order_date = ? AND normalized_order_no = ? AND execution_id = ?
        """, identity)
        row = cursor.fetchone()
        if row is None:
            return None
        stored = json.loads(row[1])
        stored.pop("reported_execution_id")
        stored["quantity"] = Decimal(stored["quantity"])
        stored["price"] = Decimal(stored["price"])
        if stored != facts:
            raise ExecutionIdentityConflictError("Conflicting fill facts for an existing execution identity")
        return row[0]

    def _is_workflow_fill(self, fill: PendingFill) -> bool:
        identity = self._execution_key(fill)
        if identity is None:
            return self._check_workflow_order(
                fill.order_no, fill.order_date,
                symbol=fill.symbol, side=fill.side,
                commda_code=fill.commda_code, received_at=fill.received_at,
                quantity=fill.quantity,
            )
        return self._match_workflow_order(
            identity[4], fill.order_date, mode="normalized",
            symbol=fill.symbol, side=fill.side,
            commda_code=fill.commda_code, received_at=fill.received_at,
            quantity=fill.quantity,
        ) is not None

    async def _process_fill_internal(
        self, fill: PendingFill, classification: str, notifications: list
    ) -> str:
        fill_datetime = f"{fill.order_date}_{fill.fill_time}"

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.cursor()
            previous = self._find_execution(cursor, fill)
            if previous is not None:
                return previous
            from .order_recovery import observe_covered_execution
            if self.execution_key and observe_covered_execution(conn, self, fill):
                return "workflow"
            identity = self._execution_key(fill)
            payload = None
            if identity is not None:
                facts = self._execution_facts(fill)
                payload = json.dumps({
                    **facts, "quantity": str(fill.quantity), "price": str(fill.price),
                    "reported_execution_id": fill.execution_id,
                }, sort_keys=True)
            realized_pnl = 0.0
            estimate = None

            if fill.side == "buy":
                cursor.execute("""
                    INSERT INTO workflow_position_lots
                    (product, provider, symbol, exchange, fill_datetime, buy_price, original_qty, remaining_qty,
                     classification, order_no, order_date, trading_mode, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    self.product, self.provider,
                    fill.symbol, fill.exchange, fill_datetime, fill.price,
                    fill.quantity, fill.quantity, classification,
                    fill.order_no, fill.order_date, self.trading_mode, datetime.now().isoformat()
                ))
            else:
                realized_pnl, estimate = self._process_sell_fifo(
                    cursor, fill.symbol, fill.quantity, fill.price, classification,
                    account_avg_price=fill.account_avg_price,
                )

            cursor.execute("""
                INSERT INTO trade_history
                (product, provider, order_no, order_date, symbol, exchange, side, quantity, price,
                 fill_datetime, classification, commda_code, realized_pnl, trading_mode, created_at,
                 execution_id, normalized_order_no, execution_payload,
                 unmatched_qty, estimate_basis_price, estimate_source, estimated_pnl,
                 currency, currency_conflict)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                self.product, self.provider,
                fill.order_no, fill.order_date, fill.symbol, fill.exchange,
                fill.side, fill.quantity, fill.price, fill_datetime,
                classification, fill.commda_code, realized_pnl, self.trading_mode, datetime.now().isoformat(),
                identity[5] if identity else None, identity[4] if identity else None, payload,
                estimate["unmatched_qty"] if estimate else None,
                estimate["estimate_basis_price"] if estimate else None,
                estimate["estimate_source"] if estimate else None,
                estimate["estimated_pnl"] if estimate else None,
                fill.currency,
                int(fill.currency_conflict),
            ))

            conn.commit()

        self.fill_revision += 1

        logger.debug(f"Processed fill: {fill.symbol} {fill.side} {fill.quantity}@{fill.price} [{classification}] ({self.trading_mode})")

        if self._on_fill_classified is not None:
            notifications.append((fill, classification))

        return classification

    async def _emit_fill_notifications(self, notifications: list) -> None:
        if self._on_fill_classified is None:
            return
        for fill, classification in notifications:
            try:
                await self._on_fill_classified(fill, classification)
            except Exception as cb_err:
                logger.warning(f"Fill-classified callback error: {cb_err}")

    def _process_sell_fifo(
        self,
        cursor: sqlite3.Cursor,
        symbol: str,
        quantity: int,
        sell_price: float,
        classification: str,
        account_avg_price: Optional[float] = None,
    ) -> Tuple[float, Optional[Dict[str, Any]]]:
        remaining_to_sell = quantity
        total_realized_pnl = 0.0

        if classification == "workflow":
            cursor.execute("""
                SELECT id, buy_price, remaining_qty, classification
                FROM workflow_position_lots
                WHERE symbol = ? AND remaining_qty > 0 AND trading_mode = ?
                  AND classification = 'workflow'
                ORDER BY fill_datetime ASC
            """, (symbol, self.trading_mode))
        elif self.execution_key is not None:
            cursor.execute("""
                SELECT id, buy_price, remaining_qty, classification
                FROM workflow_position_lots
                WHERE product=? AND provider=? AND symbol=? AND trading_mode=?
                  AND remaining_qty>0 AND classification!='workflow'
                ORDER BY fill_datetime ASC
            """, (self.product, self.provider, symbol, self.trading_mode))
        else:
            cursor.execute("""
                SELECT id, buy_price, remaining_qty, classification
                FROM workflow_position_lots
                WHERE symbol = ? AND remaining_qty > 0 AND trading_mode = ?
                ORDER BY fill_datetime ASC
            """, (symbol, self.trading_mode))

        lots = cursor.fetchall()

        for lot_id, buy_price, remaining_qty, lot_classification in lots:
            if remaining_to_sell <= 0:
                break

            sell_qty = min(remaining_to_sell, remaining_qty)
            new_remaining = remaining_qty - sell_qty

            cursor.execute("""
                UPDATE workflow_position_lots
                SET remaining_qty = ?
                WHERE id = ?
            """, (new_remaining, lot_id))

            pnl = (sell_price - buy_price) * sell_qty
            total_realized_pnl += pnl

            remaining_to_sell -= sell_qty

            logger.debug(f"FIFO sell: lot {lot_id} ({lot_classification}), "
                        f"qty={sell_qty}, pnl={pnl:.2f}")

        estimate: Optional[Dict[str, Any]] = None
        if remaining_to_sell > 0:
            if (classification == "workflow" and account_avg_price is not None
                    and account_avg_price > 0):
                estimated_pnl = (sell_price - account_avg_price) * remaining_to_sell
                estimate = {
                    "unmatched_qty": float(remaining_to_sell),
                    "estimate_basis_price": float(account_avg_price),
                    "estimate_source": "account_balance_avg_price",
                    "estimated_pnl": float(estimated_pnl),
                }
                logger.debug(f"Estimated sell tail: {symbol} qty={remaining_to_sell} "
                             f"@avg={account_avg_price} est_pnl={estimated_pnl:.2f}")
            else:
                logger.warning(f"Sell without enough position: {symbol} remaining={remaining_to_sell}")

        return total_realized_pnl, estimate
    
    @staticmethod
    def _order_date_window(order_date: Any) -> List[str]:
        try:
            base = datetime.strptime(str(order_date or "").strip(), "%Y%m%d")
        except (TypeError, ValueError):
            return []
        return [
            (base - timedelta(days=1)).strftime("%Y%m%d"),
            (base + timedelta(days=1)).strftime("%Y%m%d"),
        ]

    @staticmethod
    def _normalize_symbol(value: Any) -> str:
        return str(value or "").strip().upper()

    @staticmethod
    def _may_widen_for_media(commda_code: Optional[str]) -> bool:
        return media_channel(commda_code) != "human"

    @staticmethod
    def _naive_local(value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is not None:
            return value.astimezone().replace(tzinfo=None)
        return value

    @staticmethod
    def _parse_recorded_timestamp(value: Any) -> Optional[datetime]:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None

    @staticmethod
    def _fill_quantity_within_order(fill_quantity: Any, order_quantity: Any) -> bool:
        try:
            order_qty = float(order_quantity)
            fill_qty = float(fill_quantity)
        except (TypeError, ValueError):
            return False
        if not (math.isfinite(order_qty) and math.isfinite(fill_qty)):
            return False
        if order_qty <= 0:
            return False
        return fill_qty <= order_qty

    def _accept_widened_match(
        self,
        candidates: List[Tuple],
        order_no: str,
        order_date: str,
        symbol: Optional[str],
        side: Optional[str],
        *,
        commda_code: Optional[str] = None,
        received_at: Optional[datetime] = None,
        quantity: Optional[float] = None,
    ) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
        if len(candidates) != 1:
            if candidates:
                logger.info(
                    "주문일자 ±1일 창 후보가 %d건이라 매칭 거부(주문번호=%s, 체결=%s, 후보=%s)",
                    len(candidates), order_no, order_date,
                    [row[1] for row in candidates],
                )
            return None
        row = candidates[0]
        cand_symbol = self._normalize_symbol(row[2])
        fill_symbol = self._normalize_symbol(symbol)
        if not cand_symbol or not fill_symbol or cand_symbol != fill_symbol:
            logger.info(
                "주문일자 ±1일 창 후보의 종목이 체결과 달라 매칭 거부"
                "(주문번호=%s, 체결=%s, 주문종목=%r, 체결종목=%r)",
                order_no, order_date, row[2], symbol,
            )
            return None
        cand_side = str(row[3] or "").strip().lower()
        fill_side = str(side or "").strip().lower()
        if cand_side and fill_side and cand_side != fill_side:
            logger.info(
                "주문일자 ±1일 창 후보의 매매구분이 체결과 달라 매칭 거부"
                "(주문번호=%s, 체결=%s, 주문=%s, 체결=%s)",
                order_no, order_date, cand_side, fill_side,
            )
            return None
        if not self._fill_quantity_within_order(quantity, row[7]):
            logger.info(
                "주문일자 ±1일 창 후보의 주문 수량을 체결 수량이 넘거나 대조 불가라 매칭 거부"
                "(주문번호=%s, 체결=%s, 주문수량=%r, 체결수량=%r)",
                order_no, order_date, row[7], quantity,
            )
            return None
        ordered_at = self._naive_local(self._parse_recorded_timestamp(row[6]))
        filled_at = self._naive_local(received_at)
        if ordered_at is None or filled_at is None:
            logger.info(
                "주문일자 ±1일 창 수용에 필요한 시각 증거가 없어 매칭 거부"
                "(주문번호=%s, 체결=%s, 주문기록시각=%r, 체결수신시각=%r)",
                order_no, order_date, row[6], received_at,
            )
            return None
        gap = abs(filled_at - ordered_at)
        if gap > _WIDENED_MATCH_MAX_GAP:
            logger.info(
                "주문일자 ±1일 창 후보가 체결과 %s 떨어져 있어 매칭 거부"
                "(임계=%s, 주문번호=%s, 체결=%s)",
                gap, _WIDENED_MATCH_MAX_GAP, order_no, order_date,
            )
            return None
        logger.info("주문일자 ±1일 창에서 매칭됨(D=%s, 체결=%s, 주문번호=%s, 종목=%s, "
                    "체결수량=%r/주문수량=%r, 간격=%s)",
                    row[1], order_date, order_no, cand_symbol, quantity, row[7], gap)
        return (row[1], row[4], row[5])

    def _order_no_matches(
        self,
        target: str,
        target_norm: Optional[str],
        row_value: Any,
        *,
        mode: str,
        strict: bool,
    ) -> bool:
        if mode == "exact":
            return row_value == target
        if mode == "exact_or_normalized" and row_value == target:
            return True
        if target_norm is None:
            return False
        try:
            return self._normalize_identifier(row_value) == target_norm
        except ValueError:
            if strict:
                raise
            return False

    def _match_workflow_order(
        self,
        order_no: str,
        order_date: str,
        *,
        mode: str = "exact",
        symbol: Optional[str] = None,
        side: Optional[str] = None,
        commda_code: Optional[str] = None,
        received_at: Optional[datetime] = None,
        quantity: Optional[float] = None,
    ) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
        try:
            target_norm = self._normalize_identifier(order_no)
        except ValueError:
            target_norm = None
        columns = "order_no, order_date, symbol, side, job_id, node_id, created_at, quantity"
        scope = (self.product, self.provider, self.trading_mode)
        with sqlite3.connect(self.db_path) as conn:
            hit = conn.execute(
                f"""
                SELECT {columns} FROM workflow_orders
                WHERE product = ? AND provider = ? AND trading_mode = ?
                  AND order_date = ? AND order_no = ?
                """,
                (*scope, order_date, order_no),
            ).fetchone()
            if hit is not None and mode != "normalized":
                return (hit[1], hit[4], hit[5])
            if mode != "exact":
                rows = conn.execute(
                    f"""
                    SELECT {columns} FROM workflow_orders
                    WHERE product = ? AND provider = ? AND trading_mode = ? AND order_date = ?
                    """,
                    (*scope, order_date),
                ).fetchall()
                for row in rows:
                    if self._order_no_matches(order_no, target_norm, row[0],
                                              mode=mode, strict=(mode == "normalized")):
                        return (row[1], row[4], row[5])

            if not self._may_widen_for_media(commda_code):
                logger.debug(
                    "매체코드 %r 가 사람 채널이라 주문일자 창을 넓히지 않음"
                    "(주문번호=%s, 체결=%s)", commda_code, order_no, order_date,
                )
                return None
            window = self._order_date_window(order_date)
            if not window:
                return None
            rows = conn.execute(
                f"""
                SELECT {columns} FROM workflow_orders
                WHERE product = ? AND provider = ? AND trading_mode = ?
                  AND order_date IN ({",".join("?" * len(window))})
                """,
                (*scope, *window),
            ).fetchall()
        candidates = [row for row in rows
                      if self._order_no_matches(order_no, target_norm, row[0],
                                                mode=mode, strict=False)]
        return self._accept_widened_match(
            candidates, order_no, order_date, symbol, side,
            commda_code=commda_code, received_at=received_at, quantity=quantity,
        )

    def _check_workflow_order(
        self,
        order_no: str,
        order_date: str,
        *,
        symbol: Optional[str] = None,
        side: Optional[str] = None,
        commda_code: Optional[str] = None,
        received_at: Optional[datetime] = None,
        quantity: Optional[float] = None,
    ) -> bool:
        return self._match_workflow_order(
            order_no, order_date, mode="exact", symbol=symbol, side=side,
            commda_code=commda_code, received_at=received_at, quantity=quantity,
        ) is not None


    def get_unconfirmed_workflow_orders(
        self,
        *,
        min_age_seconds: float = 60.0,
        limit: int = 50,
        now: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        cutoff = ((now or datetime.now()) - timedelta(seconds=max(0.0, min_age_seconds))).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT o.order_no, o.order_date, o.symbol, o.exchange, o.side,
                       o.quantity, o.price, o.node_id, o.job_id, o.created_at
                  FROM workflow_orders o
                 WHERE o.product = ? AND o.provider = ? AND o.trading_mode = ?
                   AND o.created_at < ?
                   AND NOT EXISTS (
                         SELECT 1 FROM trade_history t
                          WHERE t.product = o.product
                            AND t.provider = o.provider
                            AND t.trading_mode = o.trading_mode
                            AND t.order_date = o.order_date
                            AND COALESCE(NULLIF(ltrim(t.order_no, '0'), ''), t.order_no)
                                = COALESCE(NULLIF(ltrim(o.order_no, '0'), ''), o.order_no)
                       )
                 ORDER BY o.created_at ASC
                 LIMIT ?
                """,
                (self.product, self.provider, self.trading_mode, cutoff, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_phantom_workflow_positions(
        self,
        account_quantities: Dict[str, float],
    ) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT symbol,
                       SUM(remaining_qty) AS lot_quantity,
                       SUM(remaining_qty * buy_price) / NULLIF(SUM(remaining_qty), 0) AS avg_buy_price
                  FROM workflow_position_lots
                 WHERE product = ? AND provider = ? AND trading_mode = ?
                   AND classification = 'workflow' AND remaining_qty > 0
                 GROUP BY symbol
                """,
                (self.product, self.provider, self.trading_mode),
            ).fetchall()

        normalized = {self._normalize_symbol(k): float(v) for k, v in (account_quantities or {}).items()}
        phantoms: List[Dict[str, Any]] = []
        for r in rows:
            symbol = r["symbol"]
            lot_qty = float(r["lot_quantity"] or 0)
            held = normalized.get(self._normalize_symbol(symbol), 0.0)
            missing = lot_qty - held
            if missing > 0:
                phantoms.append({
                    "symbol": symbol,
                    "lot_quantity": lot_qty,
                    "account_quantity": held,
                    "missing_quantity": missing,
                    "avg_buy_price": float(r["avg_buy_price"]) if r["avg_buy_price"] is not None else None,
                })
        return phantoms

    def get_workflow_positions(
        self,
        start_date: Optional[str] = None,
    ) -> Dict[str, PositionInfo]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            date_filter = ""
            params: list = [self.trading_mode]
            if start_date:
                date_filter = " AND fill_datetime >= ?"
                params.append(f"{start_date}_000000000")

            cursor.execute(f"""
                SELECT symbol, exchange, buy_price, remaining_qty, classification
                FROM workflow_position_lots
                WHERE remaining_qty > 0 AND classification = 'workflow' AND trading_mode = ?
                {date_filter}
            """, params)
            
            positions: Dict[str, PositionInfo] = {}
            
            for symbol, exchange, buy_price, remaining_qty, classification in cursor.fetchall():
                lot_qty = Decimal(str(remaining_qty))
                if symbol in positions:
                    pos = positions[symbol]
                    total_qty = pos.quantity + lot_qty
                    total_cost = (pos.avg_price * pos.quantity) + (Decimal(str(buy_price)) * lot_qty)
                    pos.quantity = total_qty
                    pos.avg_price = total_cost / total_qty
                else:
                    positions[symbol] = PositionInfo(
                        symbol=symbol,
                        exchange=exchange or "",
                        quantity=lot_qty,
                        avg_price=Decimal(str(buy_price)),
                        classification=classification,
                    )
            
            return positions

    async def reconcile_from_broker(self, snapshot, *, expected_revision: int,
                                    account_basis: bool = False) -> List[Dict[str, Any]]:
        from .position_reconciliation import ReconciliationUnavailable, reconcile_lots

        async with self._buffer_lock:
            if self.fill_revision != expected_revision or self._pending_fills:
                raise ReconciliationUnavailable("ledger_changed_during_account_check")
            adjustments = reconcile_lots(self, snapshot, self.execution_key, account_basis=account_basis)
            if adjustments:
                self.fill_revision += 1
            return adjustments

    async def adopt_broker_positions(self, snapshot, prices=None, *, expected_revision: int) -> List[Dict[str, Any]]:
        return await self.reconcile_from_broker(snapshot, expected_revision=expected_revision, account_basis=True)

    async def recover_order_totals(self, totals, *, expected_revision: int,
                                   cancellations=()) -> List[Dict[str, Any]]:
        from .order_recovery import recover_totals
        from .position_reconciliation import ReconciliationUnavailable
        async with self._buffer_lock:
            if self.fill_revision != expected_revision or self._pending_fills:
                raise ReconciliationUnavailable("ledger_changed_during_order_check")
            if cancellations:
                from .order_cancellation import record_cancellations
                if record_cancellations(self, cancellations):
                    self.fill_revision += 1
            recovered = recover_totals(self, totals)
            if recovered:
                self.fill_revision += 1
            return recovered

    def get_order_recoveries(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute(
                "SELECT * FROM workflow_order_recoveries WHERE product=? AND provider=? "
                "AND trading_mode=? ORDER BY id",
                (self.product, self.provider, self.trading_mode))]
        for row in rows:
            unknown = Decimal(row["unpriced_quantity"]) > 0
            row["cost_basis_status"] = "unavailable" if unknown else "estimated"
            if unknown:
                row["estimated_pnl"] = None
        return rows

    def get_position_adjustments(self, limit: int = 50) -> List[Dict[str, Any]]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with sqlite3.connect(self.db_path) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='position_adjustments'"
            ).fetchone()
            if not exists:
                return []
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM position_adjustments
                WHERE product=? AND provider=? AND trading_mode=? ORDER BY id DESC LIMIT ?
            """, (self.product, self.provider, self.trading_mode, limit)).fetchall()
            return [dict(row) for row in rows]

    def pending_position_adjustments(self, destination: str, limit: int = 100) -> List[Dict[str, Any]]:
        from .adjustment_delivery import pending_adjustments
        return pending_adjustments(self, destination, limit)

    def acknowledge_position_adjustments(self, destination: str, ids: List[int]) -> None:
        from .adjustment_delivery import acknowledge_adjustments
        acknowledge_adjustments(self, destination, ids)
    
    def get_other_positions(
        self,
        all_positions: Dict[str, Any],
    ) -> Dict[str, PositionInfo]:
        workflow_positions = self.get_workflow_positions()
        other_positions: Dict[str, PositionInfo] = {}
        
        for symbol, pos_data in all_positions.items():
            total_qty = Decimal(str(pos_data.get("quantity", 0) or pos_data.get("qty", 0) or 0))
            avg_price = pos_data.get("avg_price", 0) or pos_data.get("buy_price", 0)
            exchange = pos_data.get("exchange", "")

            workflow_qty = workflow_positions.get(symbol, PositionInfo(symbol, "", Decimal(0), Decimal(0), "")).quantity
            other_qty = total_qty - workflow_qty
            
            if other_qty > 0:
                other_positions[symbol] = PositionInfo(
                    symbol=symbol,
                    exchange=exchange,
                    quantity=other_qty,
                    avg_price=Decimal(str(avg_price)),
                    classification="other",
                )
        
        return other_positions
    
    def _infer_multipliers(
        self,
        all_positions: Dict[str, Any],
        prices: Dict[str, Decimal],
    ) -> Dict[str, Tuple[Decimal, Decimal]]:
        result: Dict[str, Tuple[Decimal, Decimal]] = {}
        for symbol, pos_data in (all_positions or {}).items():
            if not isinstance(pos_data, dict):
                continue

            direction = str(
                pos_data.get("direction") or pos_data.get("side") or "long"
            ).lower()
            side_sign = Decimal(-1) if direction.startswith("short") else Decimal(1)

            mult: Optional[Decimal] = None
            pnl_raw = pos_data.get("pnl_amount")
            if pnl_raw:
                try:
                    pnl_amount = Decimal(str(pnl_raw))
                    qty = pos_data.get("quantity", 0) or pos_data.get("qty", 0)
                    avg_raw = pos_data.get("avg_price", 0) or pos_data.get("buy_price", 0)
                    cur = prices.get(symbol)
                    if cur is None:
                        cur_raw = pos_data.get("current_price")
                        cur = Decimal(str(cur_raw)) if cur_raw is not None else None
                    if cur is not None and qty:
                        avg_d = Decimal(str(avg_raw))
                        qty_d = Decimal(str(qty))
                        cur_d = cur if isinstance(cur, Decimal) else Decimal(str(cur))
                        if avg_d > 0:
                            rel_gap = abs(cur_d - avg_d) / avg_d
                            if rel_gap >= _MULT_MIN_REL_GAP:
                                denom = (cur_d - avg_d) * qty_d * side_sign
                                if denom != 0:
                                    cand = pnl_amount / denom
                                    if _MULT_MIN <= cand <= _MULT_MAX:
                                        nearest = cand.to_integral_value(rounding=ROUND_HALF_UP)
                                        if nearest >= 1 and abs(cand - nearest) / nearest <= _MULT_INT_SNAP_REL:
                                            cand = Decimal(nearest)
                                        mult = cand
                                        self._multiplier_cache[symbol] = cand
                except (TypeError, ValueError, ArithmeticError):
                    pass

            if mult is None:
                mult = self._multiplier_cache.get(symbol, Decimal(1))
            result[symbol] = (mult, side_sign)
        return result

    def calculate_pnl(
        self,
        current_prices: Dict[str, Any],
        all_positions: Dict[str, Any],
        currency: str = "USD",
        start_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        from programgarden_core.bases import PositionDetail

        prices = {
            symbol: Decimal(str(price)) if not isinstance(price, Decimal) else price
            for symbol, price in current_prices.items()
        }

        multipliers = self._infer_multipliers(all_positions, prices)

        workflow_positions = self.get_workflow_positions(start_date=start_date)
        other_positions = self.get_other_positions(all_positions)

        wf_eval = Decimal(0)
        wf_buy = Decimal(0)
        wf_pnl = Decimal(0)
        wf_details: List[PositionDetail] = []
        wf_unpriced = 0
        wf_unbased = 0

        for symbol, pos in workflow_positions.items():
            observed_price = prices.get(symbol)
            if observed_price is None or observed_price <= 0:
                wf_unpriced += 1
            if pos.avg_price <= 0:
                wf_unbased += 1
            current_price = observed_price if (observed_price and observed_price > 0) else pos.avg_price
            mult, side_sign = multipliers.get(symbol, (Decimal(1), Decimal(1)))
            eval_amount = current_price * pos.quantity * mult
            buy_amount = pos.avg_price * pos.quantity * mult
            pnl_amount = (eval_amount - buy_amount) * side_sign
            pnl_rate = (pnl_amount / buy_amount * 100) if buy_amount else Decimal(0)

            wf_eval += eval_amount
            wf_buy += buy_amount
            wf_pnl += pnl_amount

            wf_details.append(PositionDetail(
                symbol=symbol,
                exchange=pos.exchange,
                quantity=pos.quantity,
                avg_price=pos.avg_price,
                current_price=current_price,
                pnl_amount=pnl_amount,
                pnl_rate=pnl_rate,
            ))

        wf_rate_reason: Optional[str] = None
        if not workflow_positions:
            wf_rate_reason = "no_workflow_positions"
        elif wf_unbased:
            wf_rate_reason = "basis_unreported"
        elif wf_unpriced:
            wf_rate_reason = "price_unreported"
        elif not wf_buy:
            wf_rate_reason = "no_workflow_positions"
        wf_rate = None if wf_rate_reason else (wf_pnl / wf_buy * 100)

        other_eval = Decimal(0)
        other_buy = Decimal(0)
        other_pnl = Decimal(0)
        other_details: List[PositionDetail] = []
        other_unpriced = 0
        other_unbased = 0

        for symbol, pos in other_positions.items():
            observed_price = prices.get(symbol)
            if observed_price is None or observed_price <= 0:
                other_unpriced += 1
            if pos.avg_price <= 0:
                other_unbased += 1
            current_price = observed_price if (observed_price and observed_price > 0) else pos.avg_price
            mult, side_sign = multipliers.get(symbol, (Decimal(1), Decimal(1)))
            eval_amount = current_price * pos.quantity * mult
            buy_amount = pos.avg_price * pos.quantity * mult
            pnl_amount = (eval_amount - buy_amount) * side_sign
            pnl_rate = (pnl_amount / buy_amount * 100) if buy_amount else Decimal(0)

            other_eval += eval_amount
            other_buy += buy_amount
            other_pnl += pnl_amount

            other_details.append(PositionDetail(
                symbol=symbol,
                exchange=pos.exchange,
                quantity=pos.quantity,
                avg_price=pos.avg_price,
                current_price=current_price,
                pnl_amount=pnl_amount,
                pnl_rate=pnl_rate,
            ))

        other_rate = (
            None
            if (not other_positions or other_unbased or other_unpriced or not other_buy)
            else (other_pnl / other_buy * 100)
        )

        total_eval = wf_eval + other_eval
        total_buy = wf_buy + other_buy
        total_pnl = wf_pnl + other_pnl
        total_unpriced = wf_unpriced + other_unpriced
        total_unbased = wf_unbased + other_unbased
        total_rate = (
            None
            if (not total_buy or total_unbased or total_unpriced)
            else (total_pnl / total_buy * 100)
        )
        
        anomalies = self.detect_anomalies()
        trust_score = self.calculate_trust_score(anomalies)
        
        return {
            "job_id": self.job_id,
            "broker_node_id": self.broker_node_id,
            "product": self.product,
            
            "workflow_pnl_rate": wf_rate,
            "workflow_rate_unavailable_reason": wf_rate_reason,
            "workflow_eval_amount": wf_eval,
            "workflow_buy_amount": wf_buy,
            "workflow_pnl_amount": wf_pnl,
            
            "other_pnl_rate": other_rate,
            "other_eval_amount": other_eval,
            "other_buy_amount": other_buy,
            "other_pnl_amount": other_pnl,
            
            "total_pnl_rate": total_rate,
            "total_eval_amount": total_eval,
            "total_buy_amount": total_buy,
            "total_pnl_amount": total_pnl,
            
            "workflow_positions": wf_details,
            "other_positions": other_details,
            
            "trust_score": trust_score,
            "anomaly_count": len(anomalies),
            
            "currency": currency,
            "timestamp": datetime.now(),
        }

    def personal_metrics(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute(
                "SELECT * FROM trade_history WHERE trading_mode=? ORDER BY id",
                (self.trading_mode,),
            )]
        selected = [row for row in rows if row["product"] == self.product
                    and row["provider"] == self.provider and row["classification"] == "workflow"]
        recoveries = self.get_order_recoveries()
        legacy_ids = {fill_id for recovery in recoveries for fill_id in json.loads(recovery["legacy_fill_ids"])}
        for row in selected:
            if row["id"] in legacy_ids:
                row["is_recovery"] = True
        for recovery in recoveries:
            if Decimal(recovery["recovered_quantity"]) == 0:
                continue
            selected.append({**recovery, "id": -recovery["id"],
                             "quantity": recovery["recovered_quantity"],
                             "price": recovery["recovered_price"],
                             "realized_pnl": recovery["estimated_pnl"],
                             "is_recovery": True, "classification": "workflow"})
        if recoveries:
            selected.sort(key=lambda row: (row["fill_datetime"], row["id"]))
        keys = set()
        invalid_count = False
        groups: Dict[Tuple[str, str], List[dict]] = {}
        for row in selected:
            try:
                quantity = Decimal(str(row["quantity"]))
                if not quantity.is_finite() or quantity < 0:
                    raise ValueError("Invalid execution quantity")
                if quantity == 0:
                    continue
                order_date = row["order_date"]
                if not isinstance(order_date, str) or not re.fullmatch(r"[0-9]{8}", order_date):
                    raise ValueError("Missing order date")
                datetime.strptime(order_date, "%Y%m%d")
                order_no = self._normalize_identifier(row["order_no"])
                if order_no is None:
                    raise ValueError("Missing order number")
                if not row.get("is_recovery"):
                    keys.add((order_date, order_no))
            except (ValueError, TypeError, ArithmeticError):
                invalid_count = True
            key = (row["symbol"] or "", row["exchange"] or "")
            groups.setdefault(key, []).append(row)

        realized = []
        for (symbol, exchange), fills in sorted(groups.items()):
            units = {self._currency_code(fill.get("currency")) for fill in fills}
            unit_conflict = any(fill.get("currency_conflict") for fill in fills)
            reason = None
            amount = None
            outcome = None
            group_estimated = False
            group_est_qty = Decimal(0)
            recovery_qty = recovery_profit = recovery_loss = Decimal(0)
            if self.product == "overseas_futures":
                reason = "futures_fifo_not_monetary"
            elif not symbol:
                reason = "missing_symbol"
            elif any(fill.get("cost_basis_status") == "unavailable" for fill in fills):
                reason = "incomplete_fifo_basis"
            elif len(units - {None}) > 1 or unit_conflict:
                reason = "incomplete_fifo_basis"
            else:
                try:
                    lots = []
                    total = Decimal(0)
                    trades = wins = losses = evens = 0
                    gross_profit = Decimal(0)
                    gross_loss = Decimal(0)
                    for fill in fills:
                        quantity = Decimal(str(fill["quantity"]))
                        price = Decimal(str(fill["price"]))
                        stored = Decimal(str(fill["realized_pnl"]))
                        if not all(value.is_finite() for value in (quantity, price, stored)) or quantity <= 0:
                            raise ValueError("Invalid stored fill")
                        if fill["side"] == "buy":
                            if stored != 0:
                                raise ValueError("Unexpected opening PnL")
                            lots.append([fill["fill_datetime"] or "", fill["id"], quantity, price, bool(fill.get("is_recovery"))])
                            lots.sort(key=lambda lot: (lot[0], lot[1]))
                        elif fill["side"] == "sell":
                            remaining = quantity
                            expected = Decimal(0)
                            recovery_basis = bool(fill.get("is_recovery"))
                            for lot in lots:
                                closed = min(remaining, lot[2])
                                expected += (price - lot[3]) * closed
                                recovery_basis = recovery_basis or bool(closed and lot[4])
                                lot[2] -= closed
                                remaining -= closed
                                if remaining == 0:
                                    break
                            tolerance = max(Decimal("0.000001"), abs(expected) * Decimal("0.000000001"))
                            if abs(stored - expected) > tolerance:
                                raise ValueError("Inconsistent FIFO basis")
                            trade_amount = stored
                            if remaining > 0:
                                est_basis = fill["estimate_basis_price"]
                                est_unmatched = fill["unmatched_qty"]
                                est_pnl = fill["estimated_pnl"]
                                if est_basis is None or est_unmatched is None or est_pnl is None:
                                    raise ValueError("Incomplete FIFO basis without estimate")
                                est_unmatched_d = Decimal(str(est_unmatched))
                                est_pnl_d = Decimal(str(est_pnl))
                                if est_unmatched_d != remaining or not est_pnl_d.is_finite():
                                    raise ValueError("Estimate does not cover the residual")
                                trade_amount = stored + est_pnl_d
                                group_estimated = True
                                group_est_qty += remaining
                            total += trade_amount
                            if recovery_basis:
                                group_estimated = True
                                group_est_qty += quantity
                                recovery_qty += quantity
                                recovery_profit += max(trade_amount, Decimal(0))
                                recovery_loss += max(-trade_amount, Decimal(0))
                            else:
                                trades += 1
                                wins += int(trade_amount > 0)
                                losses += int(trade_amount < 0)
                                evens += int(trade_amount == 0)
                            if trade_amount > 0:
                                gross_profit += trade_amount
                            elif trade_amount < 0:
                                gross_loss += -trade_amount
                        else:
                            raise ValueError("Unknown fill side")
                    amount = float(total)
                    if not Decimal(str(amount)).is_finite():
                        raise ValueError("Non-finite total")
                    gross_profit_f = float(gross_profit)
                    gross_loss_f = float(gross_loss)
                    if not all(Decimal(str(v)).is_finite() for v in (gross_profit_f, gross_loss_f)):
                        raise ValueError("Non-finite gross amount")
                    outcome = {"closed_trades": trades, "winning_trades": wins,
                               "losing_trades": losses, "breakeven_trades": evens,
                               "gross_profit": gross_profit_f, "gross_loss": gross_loss_f}
                except (ValueError, TypeError, ArithmeticError, OverflowError):
                    reason = "incomplete_fifo_basis"
                    outcome = None
                    group_estimated = False
                    group_est_qty = Decimal(0)
            if reason is not None:
                status = "unavailable"
                basis = None
                estimated_quantity = None
            elif group_estimated:
                status = "estimated"
                basis = ("fifo_with_order_total_recovery" if recovery_qty
                         else "fifo_with_account_avg_price_estimate")
                estimated_quantity = float(group_est_qty)
            else:
                status = "available"
                basis = "fifo"
                estimated_quantity = 0
            unit = (next(iter(units)) if len(units) == 1 and None not in units
                    and not unit_conflict
                    and self.product != "overseas_futures" else None)
            entry = {"symbol": symbol, "exchange": exchange, "currency": unit,
                     "amount": amount, "status": status, "reason": reason,
                     "basis": basis, "estimated_quantity": estimated_quantity}
            entry.update(outcome or {"closed_trades": None, "winning_trades": None,
                                     "losing_trades": None, "breakeven_trades": None,
                                     "gross_profit": None, "gross_loss": None})
            if recoveries:
                entry.update({"recovery_excluded_quantity": float(recovery_qty) if outcome else None,
                              "recovery_gross_profit": float(recovery_profit) if outcome else None,
                              "recovery_gross_loss": float(recovery_loss) if outcome else None})
            realized.append(entry)
        scored = [g for g in realized if g["closed_trades"] is not None]
        counted = [g for g in scored if g["closed_trades"] > 0]
        if not scored:
            trade_status, trade_reason = "unavailable", (
                "futures_fifo_not_monetary" if self.product == "overseas_futures"
                else "no_scorable_fifo_basis")
            closed_total = winning_total = losing_total = breakeven_total = None
        else:
            trade_status = "available" if len(scored) == len(realized) else "partial"
            trade_reason = None if trade_status == "available" else "some_groups_unscorable"
            if recoveries:
                trade_status, trade_reason = "partial", "aggregate_recovery_excluded"
            closed_total = sum(g["closed_trades"] for g in scored)
            winning_total = sum(g["winning_trades"] for g in scored)
            losing_total = sum(g["losing_trades"] for g in scored)
            breakeven_total = sum(g["breakeven_trades"] for g in scored)

        ratio = None
        ratio_status = "unavailable"
        if len(counted) != 1:
            ratio_reason = ("no_closed_trades" if not counted
                            else "multi_symbol_currency_unknown")
        else:
            group = counted[0]
            scored_profit = group["gross_profit"] - (group.get("recovery_gross_profit") or 0)
            scored_loss = group["gross_loss"] - (group.get("recovery_gross_loss") or 0)
            if scored_loss > 0:
                candidate = scored_profit / scored_loss
                if Decimal(str(candidate)).is_finite():
                    ratio, ratio_status, ratio_reason = candidate, "available", None
                else:
                    ratio_reason = "non_finite_ratio"
            else:
                ratio_reason = "no_losing_trades"

        estimated_group_count = sum(1 for g in realized if g["status"] == "estimated")
        if trade_status == "unavailable":
            closed_trade_basis = None
        else:
            closed_trade_basis = ("includes_estimates"
                                  if any(g["status"] == "estimated" for g in scored)
                                  else "measured")
        if ratio_status != "available":
            profit_loss_ratio_basis = None
        else:
            profit_loss_ratio_basis = ("includes_estimates"
                                       if counted[0]["status"] == "estimated"
                                       else "measured")

        if self.product == "overseas_futures":
            off_strategy_fills = {"hts": None, "other_api": None, "other": None, "other_codes": None,
                                  "status": "unavailable",
                                  "reason": "futures_fills_have_no_media_code"}
        else:
            in_scope = [r for r in rows if r["product"] == self.product
                        and r["provider"] == self.provider]
            off_strategy_fills = {
                "hts": sum(1 for r in in_scope if r["classification"] == "manual"),
                "other_api": sum(1 for r in in_scope if r["classification"] == "unknown_api"),
                "other": sum(1 for r in in_scope if r["classification"] == "other"),
                "other_codes": sorted({str(r["commda_code"]) for r in in_scope
                                       if r["classification"] == "other" and r["commda_code"]}),
                "status": "available", "reason": None,
            }

        return {
            "version": 3 if recoveries else 2,
            "scope": {"kind": "local_workflow_ledger", "product": self.product,
                      "provider": self.provider, "trading_mode": self.trading_mode},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "basis": "stored_fifo_gross_excluding_fees",
            "executed_order_count": None if invalid_count else len(keys),
            "executed_order_count_status": "unavailable" if invalid_count else "available",
            "executed_order_count_reason": "invalid_execution_identity" if invalid_count else None,
            "realized_pnl": realized,
            "closed_trade_count": closed_total,
            "winning_trade_count": winning_total,
            "losing_trade_count": losing_total,
            "breakeven_trade_count": breakeven_total,
            "closed_trade_status": trade_status,
            "closed_trade_reason": trade_reason,
            "closed_trade_basis": closed_trade_basis,
            "estimated_group_count": estimated_group_count,
            "profit_loss_ratio": ratio,
            "profit_loss_ratio_status": ratio_status,
            "profit_loss_ratio_reason": ratio_reason,
            "profit_loss_ratio_basis": profit_loss_ratio_basis,
            "off_strategy_fills": off_strategy_fills,
            **({"order_recovery": {"count": len(recoveries), "is_estimated": True,
                                  "basis": "broker_order_total",
                                  "excluded_from_trade_count": True}} if recoveries else {}),
            "max_drawdown": None,
            "max_drawdown_status": "unavailable",
            "max_drawdown_reason": "equity_history_unavailable",
        }
    
    def detect_anomalies(self) -> List[AnomalyResult]:
        anomalies: List[AnomalyResult] = []
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT symbol, SUM(CASE WHEN side = 'buy' THEN quantity ELSE 0 END) as buy_qty,
                       SUM(CASE WHEN side = 'sell' THEN quantity ELSE 0 END) as sell_qty
                FROM trade_history
                WHERE classification = 'workflow' AND trading_mode = ?
                GROUP BY symbol
                HAVING sell_qty > buy_qty
            """, (self.trading_mode,))
            
            for symbol, buy_qty, sell_qty in cursor.fetchall():
                anomalies.append(AnomalyResult(
                    pattern="sell_without_buy",
                    symbol=symbol,
                    description=f"Sell qty ({sell_qty}) exceeds buy qty ({buy_qty})",
                    severity=10,
                ))
            
            cursor.execute("""
                SELECT commda_code, classification FROM trade_history
                WHERE trading_mode = ?
            """, (self.trading_mode,))

            scoped = [(code, kind) for code, kind in cursor.fetchall()
                      if media_channel(code) in ("api", "unknown")]
            total_count = len(scoped)
            if total_count > 0:
                unknown_count = sum(1 for _, kind in scoped if kind == "unknown_api")
                ratio = unknown_count / total_count
                if ratio > 0.1:
                    severity = min(int(ratio * 100), 20)
                    anomalies.append(AnomalyResult(
                        pattern="unknown_api_ratio",
                        symbol="*",
                        description=f"Unknown API orders: {unknown_count}/{total_count} ({ratio*100:.1f}%)",
                        severity=severity,
                    ))
        
        return anomalies
    
    def calculate_trust_score(self, anomalies: Optional[List[AnomalyResult]] = None) -> int:
        if not self._has_workflow_orders():
            return 0

        if anomalies is None:
            anomalies = self.detect_anomalies()

        score = 100
        for anomaly in anomalies:
            score -= anomaly.severity

        return max(0, score)

    def _has_workflow_orders(self) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM workflow_orders WHERE trading_mode = ? LIMIT 1", (self.trading_mode,))
            return cursor.fetchone()[0] > 0
    
    def get_statistics(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute("SELECT COUNT(*) FROM workflow_orders WHERE trading_mode = ?", (self.trading_mode,))
            order_count = cursor.fetchone()[0]

            cursor.execute("""
                SELECT classification, COUNT(*), SUM(quantity)
                FROM trade_history
                WHERE trading_mode = ?
                GROUP BY classification
            """, (self.trading_mode,))
            fill_stats = {row[0]: {"count": row[1], "quantity": row[2]} for row in cursor.fetchall()}

            cursor.execute("""
                SELECT classification, COUNT(*), SUM(remaining_qty)
                FROM workflow_position_lots
                WHERE remaining_qty > 0 AND trading_mode = ?
                GROUP BY classification
            """, (self.trading_mode,))
            lot_stats = {row[0]: {"count": row[1], "quantity": row[2]} for row in cursor.fetchall()}

            return {
                "trading_mode": self.trading_mode,
                "workflow_orders": order_count,
                "fills_by_classification": fill_stats,
                "active_lots_by_classification": lot_stats,
                "trust_score": self.calculate_trust_score(),
            }

    def update_order_fill_price(
        self,
        order_no: str,
        order_date: str,
        fill_price: float,
    ) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                UPDATE workflow_orders
                SET price = ?
                WHERE order_no = ? AND order_date = ? AND trading_mode = ? AND (price = 0 OR price IS NULL)
            """, (fill_price, order_no, order_date, self.trading_mode))
            
            updated = cursor.rowcount > 0
            conn.commit()
            
            if updated:
                logger.debug(f"Updated order fill price: {order_no} @ {fill_price}")
            
            return updated

    def get_pending_orders(self) -> List[Dict[str, Any]]:
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT order_no, order_date, symbol, exchange, side, quantity, price, node_id
                    FROM workflow_orders
                    WHERE trading_mode = ?
                      AND created_at >= datetime('now', '-60 seconds')
                    ORDER BY created_at DESC
                """, (self.trading_mode,))
                return [
                    {
                        "order_no": row[0],
                        "order_date": row[1],
                        "symbol": row[2],
                        "exchange": row[3],
                        "side": row[4],
                        "quantity": row[5],
                        "price": row[6],
                        "node_id": row[7],
                    }
                    for row in cursor.fetchall()
                ]
        except Exception:
            return []

    def get_orders_without_fill_price(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT order_no, order_date, symbol, exchange, side, quantity, product
                FROM workflow_orders
                WHERE trading_mode = ? AND (price = 0 OR price IS NULL)
                ORDER BY created_at DESC
            """, (self.trading_mode,))
            
            return [
                {
                    "order_no": row[0],
                    "order_date": row[1],
                    "symbol": row[2],
                    "exchange": row[3],
                    "side": row[4],
                    "quantity": row[5],
                    "product": row[6],
                }
                for row in cursor.fetchall()
            ]

    def sync_fill_prices_from_history(
        self,
        fill_history: List[Dict[str, Any]],
    ) -> int:
        updated_count = 0
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            for fill in fill_history:
                order_no = fill.get("order_no", "")
                order_date = fill.get("order_date", "")
                fill_price = fill.get("fill_price", 0)
                
                if not order_no or not order_date or fill_price <= 0:
                    continue
                
                cursor.execute("""
                    UPDATE workflow_orders
                    SET price = ?
                    WHERE order_no = ? AND order_date = ? AND trading_mode = ? AND (price = 0 OR price IS NULL)
                """, (fill_price, order_no, order_date, self.trading_mode))
                
                if cursor.rowcount > 0:
                    updated_count += 1
                    logger.debug(f"Synced fill price from history: {order_no} @ {fill_price}")
            
            conn.commit()
        
        if updated_count > 0:
            logger.debug(f"Synced {updated_count} order fill prices from history")
        
        return updated_count

    BROKER_DATE_STAMP_WINDOW = timedelta(minutes=15)

    def set_broker_order_date(self, order_no: str, broker_order_date: str, *,
                              symbol: Any = None, side: Any = None, quantity: Any = None,
                              now: Optional[datetime] = None) -> bool:
        if not (isinstance(broker_order_date, str) and len(broker_order_date) == 8
                and broker_order_date.isdigit()):
            return False
        moment = now or datetime.now(timezone.utc)
        number = str(order_no).strip().lstrip("0")
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("""
                SELECT id, placed_at, broker_order_date, symbol, side, quantity FROM workflow_orders
                WHERE product=? AND provider=? AND trading_mode=? AND ltrim(order_no,'0')=?
            """, (self.product, self.provider, self.trading_mode, number)).fetchall()
            recent = []
            for row_id, placed_at, stored, row_symbol, row_side, row_quantity in rows:
                try:
                    placed = datetime.fromisoformat(str(placed_at))
                except (TypeError, ValueError):
                    continue
                if placed.tzinfo is not None and abs(moment - placed) <= self.BROKER_DATE_STAMP_WINDOW:
                    recent.append((row_id, stored))
            if len(recent) != 1:
                logger.warning("broker_order_date_not_stamped | order_no=%s book=%s recent_rows=%d",
                               number, broker_order_date, len(recent))
                return False
            row_id, stored = recent[0]
            facts = next((r for r in rows if r[0] == row_id))
            if not self._stamp_identity_matches(facts[3], facts[4], facts[5], symbol, side, quantity):
                logger.warning("broker_order_date_not_stamped | order_no=%s book=%s — the recent row "
                               "is another order (symbol/side/quantity)", number, broker_order_date)
                return False
            if stored:
                if stored != broker_order_date:
                    logger.warning("broker_order_date_conflict | order_no=%s stored=%s found=%s — kept",
                                   number, stored, broker_order_date)
                    return False
                return True
            conn.execute("UPDATE workflow_orders SET broker_order_date=? WHERE id=? AND broker_order_date IS NULL",
                         (broker_order_date, row_id))
            conn.commit()
        return True

    @staticmethod
    def _stamp_identity_matches(row_symbol, row_side, row_quantity, symbol, side, quantity) -> bool:
        if symbol is not None and str(row_symbol or "").strip().upper() != str(symbol).strip().upper():
            return False
        if side is not None and str(row_side or "").strip().lower() != str(side).strip().lower():
            return False
        if quantity is not None:
            try:
                if abs(float(row_quantity) - float(quantity)) > 1e-9:
                    return False
            except (TypeError, ValueError):
                return False
        return True

    def cancel_order(
        self,
        order_no: str,
        order_date: str,
    ) -> bool:
        if self.execution_key is not None:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute("""
                    SELECT 1 FROM workflow_orders WHERE product=? AND provider=?
                    AND trading_mode=? AND order_no=? AND order_date=?
                """, (self.product, self.provider, self.trading_mode, order_no, order_date)).fetchone()
            return row is not None

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                DELETE FROM workflow_orders
                WHERE order_no = ? AND order_date = ? AND trading_mode = ?
            """, (order_no, order_date, self.trading_mode))
            
            deleted = cursor.rowcount > 0
            conn.commit()
            
            if deleted:
                logger.info(f"Cancelled workflow order: {order_no}")
            else:
                logger.debug(f"Order not found for cancellation: {order_no}")
            
            return deleted

    def modify_order(
        self,
        order_no: str,
        order_date: str,
        new_quantity: Optional[int] = None,
        new_price: Optional[float] = None,
    ) -> bool:
        if new_quantity is None and new_price is None:
            return False
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            updates = []
            params = []
            
            if new_quantity is not None:
                updates.append("quantity = ?")
                params.append(new_quantity)
            
            if new_price is not None:
                updates.append("price = ?")
                params.append(new_price)
            
            params.extend([order_no, order_date, self.trading_mode])

            cursor.execute(f"""
                UPDATE workflow_orders
                SET {", ".join(updates)}
                WHERE order_no = ? AND order_date = ? AND trading_mode = ?
            """, params)
            
            updated = cursor.rowcount > 0
            conn.commit()
            
            if updated:
                logger.info(f"Modified workflow order: {order_no} (qty={new_quantity}, price={new_price})")
            else:
                logger.debug(f"Order not found for modification: {order_no}")
            
            return updated

    def sync_fills_from_history(
        self,
        fill_history: List[Dict[str, Any]],
    ) -> int:
        logger.error(
            "sync_fills_from_history 는 미구현이다 — 체결내역 %d건을 FIFO 원장에 반영하지 "
            "않고 건너뛴다. 실시간 체결을 놓친 구간은 워크플로우 집계에서 누락된 채로 "
            "남는다(복구 경로 없음). record_fill 의 async 호출 + 호출부 시그니처 변경이 "
            "필요한 별도 작업이다.",
            len(fill_history or []),
        )
        return 0
