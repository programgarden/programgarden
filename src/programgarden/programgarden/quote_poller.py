
from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

logger = logging.getLogger("programgarden.quote_poller")

KST = ZoneInfo("Asia/Seoul")
_CHICAGO = ZoneInfo("America/Chicago")

SPACING_MARGIN = 1.05
BACKOFF_STEPS: Tuple[float, ...] = (2.0, 4.0, 8.0, 16.0, 30.0)
BACKOFF_RESET_CLEAN_S = 60.0
TOKEN_FAILURE_PAUSE_S = 60.0
FAILURE_SUMMARY_EVERY_S = 300.0
EVENT_MERGE_S = 1.0
STALE_MIN_S = 60.0
OFF_HOURS_RECHECK_S = 30.0
KOREA_BATCH = 50
FUTURES_MULTI_BATCH = 8
O3127_FALLBACK_RATE_LIMITS = 3
O3127_FALLBACK_WINDOW_S = 600.0

RATE_LIMIT_CODES = frozenset({"IGW00201"})
READMIT_EVERY_S = 30.0
STALE_NOTICE_COOLDOWN_S = 3600.0
TRIM_NOTICE_DELAY_S = 2.0
TRIM_HOLDINGS_WAIT_S = 10.0
SESSION_TIMEOUT_S = 8.0


OK = "ok"
SKIPPED = "skipped"
RATE_LIMITED = "rate_limited"
TOKEN_FAILURE = "token_failure"
UNSUPPORTED = "unsupported"
FAILED = "failed"


@dataclass
class Quote:
    symbol: str
    price: float
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    volume: int = 0
    date: Optional[str] = None


@dataclass
class QuoteResult:
    status: str
    quotes: Dict[str, Quote] = field(default_factory=dict)
    reason: str = ""


def _calendar_open(name: str, now: datetime) -> bool:
    from programgarden_core.market_calendar import scheduled_session_open

    return scheduled_session_open(name, now)


def futures_week_open(now: datetime) -> bool:
    local = now.astimezone(_CHICAGO)
    wd = local.weekday()
    if wd == 5:
        return False
    if wd == 4 and local.hour >= 17:
        return False
    if wd == 6 and local.hour < 17:
        return False
    return True


_CME_GROUP = frozenset({"CME", "CBOT", "NYMEX", "COMEX", "CMX", "NYM", "CBT", "GLOBEX"})
_HKEX = frozenset({"HKEX", "HKFE", "HKF"})
_LME = frozenset({"LME"})
_HONG_KONG = ZoneInfo("Asia/Hong_Kong")
_LONDON = ZoneInfo("Europe/London")


def futures_exchange_open(exchange: Optional[str], now: datetime) -> Optional[bool]:
    ex = (exchange or "").strip().upper()
    if ex in _CME_GROUP:
        if not futures_week_open(now):
            return False
        local = now.astimezone(_CHICAGO)
        return local.hour != 16
    if ex in _HKEX:
        local = now.astimezone(_HONG_KONG)
        wd, minutes = local.weekday(), local.hour * 60 + local.minute
        if minutes < 3 * 60:
            return 1 <= wd <= 5
        if wd >= 5:
            return False
        return minutes >= 8 * 60 + 30
    if ex in _LME:
        local = now.astimezone(_LONDON)
        return local.weekday() < 5 and 1 <= local.hour < 19
    return None


def _until_next_check(wall: datetime) -> float:
    to_minute = 60.0 - (wall.second + wall.microsecond / 1e6) + 0.05
    return max(0.05, min(OFF_HOURS_RECHECK_S, to_minute))


def default_market_open(product: str, now: datetime) -> bool:
    try:
        if product == "korea_stock":
            return _calendar_open("XKRX", now)
        if product == "overseas_stock":
            return _calendar_open("XNYS", now)
        if product == "overseas_futures":
            return futures_week_open(now)
    except Exception:
        return True
    return True


def _num(value: Any) -> float:
    try:
        return float(value) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _classify(resp: Any) -> Tuple[str, str]:
    from programgarden_finance.ls.token_errors import TOKEN_MESSAGE_PATTERNS, TOKEN_RSP_CODES

    rsp_cd = str(getattr(resp, "rsp_cd", "") or "")
    rsp_msg = str(getattr(resp, "rsp_msg", "") or "")
    error_msg = str(getattr(resp, "error_msg", "") or "")
    status = getattr(resp, "status_code", None)
    if rsp_cd in RATE_LIMIT_CODES or status == 429:
        return RATE_LIMITED, rsp_cd or "HTTP 429"
    if "Rate limit exceeded" in error_msg:
        return SKIPPED, "bucket busy"
    text = f"{rsp_msg} {error_msg}".lower()
    if rsp_cd in TOKEN_RSP_CODES or status in (401, 403) or any(p in text for p in TOKEN_MESSAGE_PATTERNS):
        return TOKEN_FAILURE, rsp_cd or (f"HTTP {status}" if status else "token")
    if error_msg or (status is not None and status >= 400):
        return FAILED, rsp_cd or error_msg[:80] or f"HTTP {status}"
    return OK, ""


class LSQuoteTransport:

    def __init__(self, ls: Any):
        self._ls = ls

    @staticmethod
    def _options(count: int, key: str):
        from programgarden_finance.ls.models import SetupOptions

        return SetupOptions(
            rate_limit_count=count,
            rate_limit_seconds=1,
            on_rate_limit="stop",
            rate_limit_key=key,
            transient_retries=0,
            log_failures=False,
        )

    @staticmethod
    async def _send(tr: Any, session: Any) -> Any:
        return await tr._req_async_with_session(session)

    async def overseas_stock(self, entry: Dict[str, str], session: Any) -> QuoteResult:
        from programgarden_finance.ls.overseas_stock.market.g3101.blocks import G3101InBlock

        symbol, code = entry["symbol"], entry["ls_exchange_code"]
        tr = self._ls.overseas_stock().market().g3101(
            body=G3101InBlock(delaygb="R", keysymbol=f"{code}{symbol}", exchcd=code, symbol=symbol),
            options=self._options(2, "g3101"),
        )
        if tr.is_rate_limited():
            return QuoteResult(SKIPPED, reason="bucket busy")
        resp = await self._send(tr, session)
        status, reason = _classify(resp)
        if status != OK:
            return QuoteResult(status, reason=reason)
        block = getattr(resp, "block", None)
        price = _num(getattr(block, "price", 0)) if block is not None else 0.0
        if price <= 0:
            return QuoteResult(FAILED, reason="no price")
        quote = Quote(
            symbol=symbol, price=price, open=_num(block.open), high=_num(block.high),
            low=_num(block.low), volume=int(_num(block.volume)),
        )
        return QuoteResult(OK, {symbol: quote})

    async def futures_single(self, symbol: str, session: Any) -> QuoteResult:
        from programgarden_finance.ls.overseas_futureoption.market.o3105.blocks import O3105InBlock

        tr = self._ls.overseas_futureoption().market().o3105(
            body=O3105InBlock(symbol=symbol), options=self._options(2, "o3105"),
        )
        if tr.is_rate_limited():
            return QuoteResult(SKIPPED, reason="bucket busy")
        resp = await self._send(tr, session)
        status, reason = _classify(resp)
        if status != OK:
            return QuoteResult(status, reason=reason)
        b = getattr(resp, "block", None)
        price = _num(getattr(b, "TrdP", 0)) if b is not None else 0.0
        if price <= 0:
            return QuoteResult(FAILED, reason="no price")
        quote = Quote(
            symbol=symbol, price=price, open=_num(b.OpenP), high=_num(b.HighP), low=_num(b.LowP),
            volume=int(_num(b.TotQ)), date=(str(b.KorDate).strip() or None),
        )
        return QuoteResult(OK, {symbol: quote})

    async def futures_multi(self, symbols: Sequence[str], session: Any) -> QuoteResult:
        from programgarden_finance.ls.overseas_futureoption.market.o3127.blocks import (
            O3127InBlock, O3127InBlock1,
        )

        tr = self._ls.overseas_futureoption().market().o3127(
            O3127InBlock(nrec=len(symbols)),
            [O3127InBlock1(mktgb="F", symbol=s) for s in symbols],
            options=self._options(1, "o3127"),
        )
        if tr.is_rate_limited():
            return QuoteResult(SKIPPED, reason="bucket busy")
        resp = await self._send(tr, session)
        status, reason = _classify(resp)
        if status != OK:
            if status == FAILED and getattr(resp, "status_code", None) is not None:
                return QuoteResult(UNSUPPORTED, reason=reason)
            return QuoteResult(status, reason=reason)
        quotes: Dict[str, Quote] = {}
        for b in getattr(resp, "block", None) or []:
            sym = str(getattr(b, "symbol", "") or "").strip()
            price = _num(getattr(b, "price", 0))
            if sym and price > 0:
                quotes[sym] = Quote(
                    symbol=sym, price=price, open=_num(b.open), high=_num(b.high),
                    low=_num(b.low), volume=int(_num(b.volume)),
                )
        requested = {s.strip() for s in symbols}
        if not quotes or not requested.issubset(quotes):
            missing = sorted(requested - set(quotes))
            return QuoteResult(UNSUPPORTED, reason=f"o3127 missing rows for {','.join(missing[:3])}")
        return QuoteResult(OK, {s: quotes[s] for s in requested})

    async def korea_stock(self, codes: Sequence[str], session: Any) -> QuoteResult:
        from programgarden_finance.ls.korea_stock.market.t8407.blocks import T8407InBlock

        tr = self._ls.korea_stock().market().t8407(
            body=T8407InBlock(nrec=len(codes), shcode="".join(codes)),
            options=self._options(1, "t8407"),
        )
        if tr.is_rate_limited():
            return QuoteResult(SKIPPED, reason="bucket busy")
        resp = await self._send(tr, session)
        status, reason = _classify(resp)
        if status != OK:
            return QuoteResult(status, reason=reason)
        quotes: Dict[str, Quote] = {}
        for b in getattr(resp, "block", None) or []:
            code = str(getattr(b, "shcode", "") or "").strip()
            price = _num(getattr(b, "price", 0))
            if code and price > 0:
                quotes[code] = Quote(
                    symbol=code, price=price, open=_num(b.open), high=_num(b.high),
                    low=_num(b.low), volume=int(_num(b.volume)),
                )
        if not quotes:
            return QuoteResult(FAILED, reason="no usable rows")
        return QuoteResult(OK, quotes)


def default_session_factory():
    import aiohttp

    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=4, keepalive_timeout=75),
        timeout=aiohttp.ClientTimeout(total=SESSION_TIMEOUT_S),
    )


@dataclass
class _NodeFeed:
    node_id: str
    symbols_raw: List[Any] = field(default_factory=list)
    bars: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    dirty: bool = False
    last_changed: Optional[str] = None
    last_emit: float = float("-inf")
    stale: bool = False
    stale_notified: bool = False
    last_stale_notice: float = float("-inf")
    stored: Optional[frozenset] = None


class SymbolNotAdmitted(ValueError):
    """"""


class QuotePoller:

    def __init__(
        self,
        *,
        context: Any,
        product: str,
        transport: Any,
        appkey: Optional[str],
        interval_s: float,
        session_factory: Callable[[], Any] = default_session_factory,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        market_open: Optional[Callable[[str, datetime], bool]] = None,
        held_provider: Optional[Callable[[], Any]] = None,
        tier_label: Optional[str] = None,
        holdings_known: Optional[Callable[[], Optional[bool]]] = None,
        holdings_incomplete: Optional[Callable[[], bool]] = None,
        exchange_of: Optional[Callable[[str], Optional[str]]] = None,
    ):
        if product not in ("overseas_stock", "overseas_futures", "korea_stock"):
            raise ValueError(f"unsupported product: {product!r}")
        self.context = context
        self.product = product
        self.transport = transport
        self.appkey = appkey
        self.interval_s = 0.0
        self.spacing_s = 0.0
        self.set_interval(interval_s)
        self._session_factory = session_factory
        self._session: Any = None
        self.sessions_created = 0
        self._clock = clock
        self._wall_clock = wall_clock
        self._sleep = sleep
        self._market_open = market_open or default_market_open

        self._owners: Dict[str, Tuple[str, List[Dict[str, str]]]] = {}
        self._wanted: Dict[str, Tuple[str, List[Dict[str, str]], Dict[str, Any], Any]] = {}
        self._owner_held_last: Dict[str, frozenset] = {}
        self._held_provider = held_provider
        self._holdings_known = holdings_known
        self._holdings_incomplete = holdings_incomplete
        self._holdings_seen = False
        self._held_last: frozenset = frozenset()
        self._sym_open: Dict[str, bool] = {}
        self._exchange_of = exchange_of
        self._budget_version = -1
        self._last_readmit = float("-inf")
        self._last_quote: Dict[str, Quote] = {}
        self.tier_label = tier_label
        self._pending_trim: Dict[str, None] = {}
        self._trim_reported: set = set()
        self._trim_task: Optional[asyncio.Task] = None
        self._feeds: Dict[str, _NodeFeed] = {}
        self._last: Dict[str, Tuple[float, int]] = {}
        self._last_ok: Dict[str, float] = {}
        self._rr = 0

        self._backoff_idx = -1
        self._backoff_until = 0.0
        self._last_rate_limit = float("-inf")
        self._pause_until = 0.0
        self._o3127_rate_limits: List[float] = []
        self.futures_fallback = False

        self._failures: Dict[str, int] = {}
        self._last_summary = clock()
        self._was_open: Optional[bool] = None
        self.calls = 0
        self.skips = 0

        self._task: Optional[asyncio.Task] = None
        self._stopped = False

    def set_interval(self, interval_s: float) -> None:
        from programgarden.symbol_budget import checked_poll_interval

        self.interval_s = checked_poll_interval(self.product, interval_s)
        self.spacing_s = self.interval_s * SPACING_MARGIN

    def active(self) -> bool:
        return bool(self._owners)

    def register(self, owner: str, node_id: str, entries: Sequence[Dict[str, Any]],
                 symbols_raw: Optional[Sequence[Any]] = None) -> None:
        budget = self.context.symbol_budget
        clean: List[Dict[str, str]] = []
        for e in entries:
            sym = str(e.get("symbol", "") or "").strip()
            if not sym:
                continue
            if not budget.is_admitted(self.product, sym):
                raise SymbolNotAdmitted(f"{self.product}:{sym} was not admitted by the symbol budget")
            item = {"symbol": sym}
            if e.get("ls_exchange_code"):
                item["ls_exchange_code"] = str(e["ls_exchange_code"])
            clean.append(item)
        self._owners[owner] = (node_id, clean)
        feed = self._feeds.setdefault(node_id, _NodeFeed(node_id=node_id))
        known = {self._raw_symbol(r) for r in feed.symbols_raw}
        for raw in (symbols_raw or []):
            if self._raw_symbol(raw) not in known:
                feed.symbols_raw.append(raw)
                known.add(self._raw_symbol(raw))
        self._prune_feed(node_id)
        now = self._clock()
        today = self._wall_clock().astimezone(KST).strftime("%Y%m%d")
        for item in clean:
            self._last_ok.setdefault(item["symbol"], now)
            cached = self._last_quote.get(item["symbol"])
            if cached is not None and item["symbol"] not in feed.bars:
                self._update_bar(feed, cached, today)

    def unregister(self, owner: str) -> None:
        entry = self._owners.pop(owner, None)
        self._wanted.pop(owner, None)
        self._owner_held_last.pop(owner, None)
        if entry is not None:
            self._prune_feed(entry[0])

    def _held_now(self) -> frozenset:
        if self._held_provider is None:
            return frozenset()
        try:
            return frozenset(self._held_provider() or ())
        except Exception:
            return self._held_last

    def _owner_held_now(self, owner: str) -> frozenset:
        from programgarden_core.symbol_caps import normalize_symbol

        source = self._wanted[owner][3]
        if callable(source):
            try:
                held = frozenset(s for s in (normalize_symbol(r) for r in (source() or ())) if s)
            except Exception:
                held = self._owner_held_last.get(owner, frozenset())
        else:
            held = frozenset(source or ())
        self._owner_held_last[owner] = held
        return held

    def request(self, owner: str, node_id: str, wanted: Sequence[Dict[str, Any]],
                raw_by_symbol: Optional[Dict[str, Any]] = None,
                owner_held: Any = ()) -> Tuple[List[str], List[str]]:
        clean = []
        seen = set()
        for e in wanted:
            sym = str(e.get("symbol", "") or "").strip()
            if sym and sym not in seen:
                seen.add(sym)
                clean.append(dict(e, symbol=sym))
        source = owner_held if callable(owner_held) else frozenset(owner_held or ())
        self._wanted[owner] = (node_id, clean, dict(raw_by_symbol or {}), source)
        held = self._held_now()
        self._held_last = held
        budget = self.context.symbol_budget
        budget.set_held(self.product, held, incomplete=self._incomplete_now())
        admitted, dropped = budget.admit(
            self.product, owner, [e["symbol"] for e in clean], held=self._owner_held_now(owner),
        )
        if self._holdings_known is not None and not self._holdings_seen and self._holdings_known_now():
            self._holdings_seen = True
        self._sync_registrations(requested={owner: dropped})
        return admitted, dropped

    def _sync_registrations(self, requested: Optional[Dict[str, List[str]]] = None) -> None:
        requested = requested or {}
        budget = self.context.symbol_budget
        trimmed: List[str] = [s for dropped in requested.values() for s in dropped]
        for owner, (node_id, wanted, raw_by_symbol, _held) in list(self._wanted.items()):
            keep = set(budget.admitted_for(self.product, owner))
            entries = [e for e in wanted if e["symbol"] in keep]
            current = self._owners.get(owner)
            before = [e["symbol"] for e in current[1]] if current is not None else []
            if owner not in requested:
                trimmed.extend(s for s in before if s not in keep)
                if current is not None and current[0] == node_id and before == [e["symbol"] for e in entries]:
                    continue
            if entries:
                self.register(owner, node_id, entries,
                              symbols_raw=[raw_by_symbol.get(e["symbol"], {"symbol": e["symbol"]}) for e in entries])
            else:
                entry = self._owners.pop(owner, None)
                if entry is not None:
                    self._prune_feed(entry[0])
        self._budget_version = budget.version
        if trimmed:
            for sym in trimmed:
                self._pending_trim.setdefault(sym, None)
            self._schedule_trim_notice()

    def _incomplete_now(self) -> Optional[bool]:
        if self._holdings_incomplete is None:
            return None
        try:
            return bool(self._holdings_incomplete())
        except Exception:
            return True

    def _holdings_known_now(self) -> bool:
        if self._holdings_known is None:
            return True
        try:
            return self._holdings_known() is True
        except Exception:
            return False

    def _maybe_readmit(self, now: float) -> None:
        first_read = False
        if not self._holdings_seen and self._holdings_known is not None and self._holdings_known_now():
            self._holdings_seen = True
            first_read = True
        if not self._wanted or (not first_read and now - self._last_readmit < READMIT_EVERY_S):
            return
        self._last_readmit = now
        held = self._held_now()
        self._held_last = held
        budget = self.context.symbol_budget
        budget.set_held(self.product, held,
                        owner_held={owner: self._owner_held_now(owner) for owner in list(self._wanted)},
                        incomplete=self._incomplete_now())
        if budget.version != self._budget_version:
            self._sync_registrations()

    def _prune_feed(self, node_id: str) -> None:
        feed = self._feeds.get(node_id)
        if feed is None:
            return
        live = {e["symbol"] for node, entries in self._owners.values() if node == node_id for e in entries}
        for sym in list(feed.bars):
            if sym not in live:
                feed.bars.pop(sym, None)
        feed.symbols_raw = [r for r in feed.symbols_raw if self._raw_symbol(r).upper() in live
                            or self._raw_symbol(r) in live]

    def _schedule_trim_notice(self) -> None:
        if self._trim_task is not None and not self._trim_task.done():
            return
        try:
            self._trim_task = asyncio.get_running_loop().create_task(self._flush_trim_notice())
        except RuntimeError:
            self._trim_task = None

    async def _flush_trim_notice(self) -> None:
        await asyncio.sleep(TRIM_NOTICE_DELAY_S)
        waited = 0.0
        while not self._holdings_known_now() and waited < TRIM_HOLDINGS_WAIT_S:
            await asyncio.sleep(0.5)
            waited += 0.5
        if self._holdings_known_now() and not self._holdings_seen:
            self._maybe_readmit(self._clock())
        dropped = [s for s in self._pending_trim if not self.context.symbol_budget.is_admitted(self.product, s)]
        self._pending_trim.clear()
        if not dropped:
            return
        from programgarden_core.symbol_caps import trim_notice_message_ko

        day = self._wall_clock().astimezone(KST).strftime("%Y%m%d")
        report_key = (frozenset(dropped), day)
        if report_key in self._trim_reported:
            return
        self._trim_reported = {k for k in self._trim_reported if k[1] == day}
        self._trim_reported.add(report_key)
        budget = self.context.symbol_budget
        cap = budget.cap_for(self.product)
        kept = budget.counted_symbols(self.product)
        message = trim_notice_message_ko(self.product, cap if cap is not None else len(kept), kept, dropped,
                                         self.tier_label)
        logger.warning("Symbol cap trimmed %d %s symbols (cap %s)", len(dropped), self.product, cap)
        self._run_log("warning", message, None,
                      data={"code": "SYMBOL_CAP_TRIMMED", "product": self.product, "cap": cap,
                            "kept": kept, "dropped": dropped})

    @staticmethod
    def _raw_symbol(raw: Any) -> str:
        if isinstance(raw, dict):
            return str(raw.get("symbol", "") or "").strip()
        return str(raw or "").strip()

    def symbols(self) -> List[Dict[str, str]]:
        seen: Dict[str, Dict[str, str]] = {}
        for _node, entries in self._owners.values():
            for e in entries:
                seen.setdefault(e["symbol"], e)
        return list(seen.values())

    def _nodes_for(self, symbol: str) -> List[str]:
        return [node for node, entries in self._owners.values() if any(e["symbol"] == symbol for e in entries)]

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopped = False
            self._task = asyncio.create_task(self._run(), name=f"quote-poller-{self.product}")

    async def stop(self) -> None:
        self._stopped = True
        trim, self._trim_task = self._trim_task, None
        if trim is not None and not trim.done():
            trim.cancel()
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        await self._close_session()

    async def _close_session(self) -> None:
        session, self._session = self._session, None
        if session is not None:
            try:
                await session.close()
            except Exception:
                pass

    def _ensure_session(self) -> Any:
        if self._session is None:
            self._session = self._session_factory()
            self.sessions_created += 1
        return self._session

    async def _run(self) -> None:
        while not self._stopped:
            try:
                delay = await self.run_turn()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._count_failure(f"turn error: {type(e).__name__}")
                delay = self.spacing_s
            if not isinstance(delay, (int, float)) or not math.isfinite(delay):
                delay = self.spacing_s
            await self._sleep(max(delay, 0.05))

    def _paused_for(self, now: float) -> float:
        from programgarden_finance.ls import poll_gate

        return max(
            poll_gate.paused_for(self.appkey),
            self._backoff_until - now,
            self._pause_until - now,
            0.0,
        )

    async def run_turn(self) -> float:
        now = self._clock()
        wall = self._wall_clock()
        is_open = self._market_open(self.product, wall)
        if not is_open:
            if self._was_open:
                await self._close_session()
                self._clear_pending_events()
            self._was_open = False
            return _until_next_check(wall)
        if self._was_open is False:
            for sym in list(self._last_ok):
                self._last_ok[sym] = now
            self._clear_pending_events()
            for feed in self._feeds.values():
                feed.bars.clear()
                if feed.stored:
                    self._store(feed, {})
            self._last_quote.clear()
        self._was_open = True

        self._maybe_readmit(now)
        await self._flush_events(now)
        self._maybe_summarize(now)

        if self._backoff_idx >= 0 and now - self._last_rate_limit >= BACKOFF_RESET_CLEAN_S:
            self._backoff_idx = -1

        paused = self._paused_for(now)
        if paused > 0:
            await self._check_stale(now)
            return paused

        entries = self.symbols()
        if not entries:
            return self.spacing_s
        if self.product == "overseas_futures":
            entries = self._open_futures_entries(entries, now, wall)
            if not entries:
                await self._check_stale(now)
                return _until_next_check(wall)

        try:
            result = await self._call(entries)
            now = self._clock()
            await self._apply(result, now)
            await self._flush_events(now)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._count_failure(f"turn error: {type(e).__name__}")
            now = self._clock()
        await self._check_stale(now)
        return self.spacing_s

    def _contract_exchange(self, symbol: str) -> Optional[str]:
        if self._exchange_of is None:
            return None
        try:
            ex = self._exchange_of(symbol)
        except Exception:
            return None
        return ex if isinstance(ex, str) and ex.strip() else None

    def _open_futures_entries(self, entries: List[Dict[str, str]], now: float,
                              wall: datetime) -> List[Dict[str, str]]:
        open_entries = []
        for e in entries:
            sym = e["symbol"]
            state = futures_exchange_open(self._contract_exchange(sym), wall)
            is_open = True if state is None else bool(state)
            was_open = self._sym_open.get(sym)
            self._sym_open[sym] = is_open
            if not is_open:
                self._last_ok[sym] = now
                continue
            if was_open is False:
                self._last_ok[sym] = now
                self._last_quote.pop(sym, None)
                for feed in self._feeds.values():
                    if feed.bars.pop(sym, None) is not None and feed.stored is not None:
                        self._store(feed, self._fresh_bars(feed, now))
            open_entries.append(e)
        return open_entries

    async def _call(self, entries: List[Dict[str, str]]) -> QuoteResult:
        session = self._ensure_session()
        if self.product == "overseas_stock":
            entry = entries[self._rr % len(entries)]
            self._rr += 1
            self.calls += 1
            return await self.transport.overseas_stock(entry, session)
        if self.product == "korea_stock":
            batches = [entries[i:i + KOREA_BATCH] for i in range(0, len(entries), KOREA_BATCH)]
            batch = batches[self._rr % len(batches)]
            self._rr += 1
            self.calls += 1
            return await self.transport.korea_stock([e["symbol"] for e in batch], session)
        symbols = [e["symbol"] for e in entries]
        if len(symbols) == 1 or self.futures_fallback:
            sym = symbols[self._rr % len(symbols)]
            self._rr += 1
            self.calls += 1
            return await self.transport.futures_single(sym, session)
        batches = [symbols[i:i + FUTURES_MULTI_BATCH] for i in range(0, len(symbols), FUTURES_MULTI_BATCH)]
        batch = batches[self._rr % len(batches)]
        self._rr += 1
        self.calls += 1
        result = await self.transport.futures_multi(batch, session)
        if result.status == UNSUPPORTED:
            self._switch_to_fallback(result.reason or "o3127 refused the request")
        elif result.status == RATE_LIMITED:
            now = self._clock()
            self._o3127_rate_limits = [t for t in self._o3127_rate_limits if now - t <= O3127_FALLBACK_WINDOW_S]
            self._o3127_rate_limits.append(now)
            if len(self._o3127_rate_limits) >= O3127_FALLBACK_RATE_LIMITS:
                self._switch_to_fallback("o3127 rate-limited 3 times in 10 minutes")
        return result

    def _switch_to_fallback(self, reason: str) -> None:
        if not self.futures_fallback:
            self.futures_fallback = True
            logger.warning("Overseas futures price check switched to one symbol per call: %s", reason)

    async def _apply(self, result: QuoteResult, now: float) -> None:
        status = result.status
        if status == SKIPPED:
            self.skips += 1
            return
        if status == RATE_LIMITED:
            self._last_rate_limit = now
            self._backoff_idx = min(self._backoff_idx + 1, len(BACKOFF_STEPS) - 1)
            self._backoff_until = now + BACKOFF_STEPS[self._backoff_idx]
            self._count_failure("too many calls")
            return
        if status == TOKEN_FAILURE:
            self._pause_until = now + TOKEN_FAILURE_PAUSE_S
            self._count_failure("login token")
            return
        if status != OK:
            self._count_failure(result.reason or status)
            return
        today = self._wall_clock().astimezone(KST).strftime("%Y%m%d")
        for sym, q in result.quotes.items():
            self._last_ok[sym] = now
            self._last_quote[sym] = q
            key = (q.price, q.volume)
            if self._last.get(sym) == key:
                continue
            self._last[sym] = key
            for node_id in self._nodes_for(sym):
                feed = self._feeds.get(node_id)
                if feed is not None:
                    self._update_bar(feed, q, today)

    @staticmethod
    def _update_bar(feed: "_NodeFeed", q: Quote, today: str) -> None:
        sym = q.symbol
        date = q.date or today
        bar = feed.bars.get(sym)
        if bar is None or bar.get("date") != date:
            feed.bars[sym] = {
                "date": date,
                "open": q.open if q.open > 0 else q.price,
                "high": q.high if q.high > 0 else q.price,
                "low": q.low if q.low > 0 else q.price,
                "close": q.price,
                "volume": q.volume,
            }
        else:
            if q.high > 0:
                bar["high"] = q.high
            if q.low > 0:
                bar["low"] = q.low
            bar["close"] = q.price
            bar["volume"] = q.volume
        feed.dirty = True
        feed.last_changed = sym

    def _clear_pending_events(self) -> None:
        for feed in self._feeds.values():
            feed.dirty = False

    async def _flush_events(self, now: float) -> None:
        for feed in list(self._feeds.values()):
            if not feed.dirty or now - feed.last_emit < EVENT_MERGE_S:
                continue
            feed.dirty = False
            feed.last_emit = now
            await self._emit(feed, now)

    def _fresh_bars(self, feed: _NodeFeed, now: Optional[float]) -> Dict[str, Dict[str, Any]]:
        if now is None:
            return dict(feed.bars)
        threshold = self._stale_threshold()
        return {s: bar for s, bar in feed.bars.items() if now - self._last_ok.get(s, now) <= threshold}

    def _store(self, feed: _NodeFeed, bars: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        ctx = self.context
        ohlcv_data = {s: [dict(bar)] for s, bar in bars.items()}
        ctx.set_node_state(feed.node_id, "ohlcv_bars", {s: dict(b) for s, b in bars.items()})
        ctx.set_output(feed.node_id, "symbols", list(feed.symbols_raw))
        ctx.set_output(feed.node_id, "ohlcv_data", ohlcv_data)
        ctx.set_output(feed.node_id, "data", ohlcv_data)
        if self.product == "overseas_futures":
            ctx.set_output(feed.node_id, "trades", [])
        feed.stored = frozenset(bars)
        return ohlcv_data

    def _restore_fresh(self, now: float) -> None:
        for feed in list(self._feeds.values()):
            if feed.stored is None:
                continue
            fresh = self._fresh_bars(feed, now)
            if frozenset(fresh) != feed.stored:
                self._store(feed, fresh)

    async def _emit(self, feed: _NodeFeed, now: Optional[float] = None) -> None:
        ctx = self.context
        if getattr(ctx, "is_shutdown", False):
            return
        bars = self._fresh_bars(feed, now)
        if not bars:
            if feed.stored:
                self._store(feed, {})
            return
        if feed.last_changed not in bars:
            feed.last_changed = next(iter(bars))
        ohlcv_data = self._store(feed, bars)
        output = {"ohlcv_data": ohlcv_data, "symbol": feed.last_changed, "data": ohlcv_data}
        if self.product == "overseas_futures":
            output["trades"] = []
        try:
            await ctx.notify_output_update(node_id=feed.node_id, node_type="RealMarketDataNode", outputs=output)
        except Exception:
            pass
        await ctx.emit_event(
            event_type="market_data",
            source_node_id=feed.node_id,
            data=output,
            trigger_nodes=[],
        )

    def _stale_threshold(self) -> float:
        n = max(len(self.symbols()), 1)
        if self.product == "korea_stock":
            per_round = -(-n // KOREA_BATCH)
        elif self.product == "overseas_futures" and n > 1 and not self.futures_fallback:
            per_round = -(-n // FUTURES_MULTI_BATCH)
        else:
            per_round = n
        return max(STALE_MIN_S, 3 * per_round * self.spacing_s)

    async def _check_stale(self, now: float) -> None:
        self._restore_fresh(now)
        threshold = self._stale_threshold()
        from programgarden_core.symbol_caps import PRODUCT_LABELS_KO

        label = PRODUCT_LABELS_KO.get(self.product, self.product)
        for feed in list(self._feeds.values()):
            syms = [e["symbol"] for node, entries in self._owners.values() if node == feed.node_id for e in entries]
            if not syms:
                continue
            stale_syms = [s for s in syms if now - self._last_ok.get(s, now) > threshold]
            if stale_syms and not feed.stale:
                feed.stale = True
                if now - feed.last_stale_notice < STALE_NOTICE_COOLDOWN_S:
                    continue
                feed.last_stale_notice = now
                feed.stale_notified = True
                message = (
                    f"{label} 현재가를 {int(threshold)}초 넘게 받지 못하고 있어요 "
                    f"({', '.join(stale_syms[:5])}). 가격이 다시 들어오면 알려 드릴게요."
                )
                logger.warning("Price check stale for %s on %s: %s", feed.node_id, self.product, ",".join(stale_syms[:5]))
                self._run_log("warning", message, feed.node_id)
                await self._notice("QUOTE_STALE", message, {"node_id": feed.node_id, "product": self.product,
                                                             "symbols": stale_syms})
            elif not stale_syms and feed.stale:
                feed.stale = False
                if not feed.stale_notified:
                    continue
                feed.stale_notified = False
                logger.info("Price check recovered for %s on %s", feed.node_id, self.product)
                self._run_log("info", f"{label} 현재가가 다시 들어오고 있어요.", feed.node_id)
                await self._notice("QUOTE_RECOVERED", f"{label} 현재가가 다시 들어오고 있어요.",
                                   {"node_id": feed.node_id, "product": self.product})

    def _run_log(self, level: str, message: str, node_id: Optional[str],
                 data: Optional[Dict[str, Any]] = None) -> None:
        log = getattr(self.context, "log", None)
        if log is None:
            return
        try:
            if data is not None:
                try:
                    log(level, message, node_id, data)
                    return
                except TypeError:
                    pass
            log(level, message, node_id)
        except Exception:
            pass

    async def _notice(self, code: str, message: str, data: Dict[str, Any]) -> None:
        notify = getattr(self.context, "notify_system_notice", None)
        if notify is None:
            return
        try:
            await notify(code, message, data)
        except Exception:
            pass

    def _count_failure(self, reason: str) -> None:
        self._failures[reason] = self._failures.get(reason, 0) + 1

    def _maybe_summarize(self, now: float) -> None:
        if not self._failures or now - self._last_summary < FAILURE_SUMMARY_EVERY_S:
            return
        summary = ", ".join(f"{k} x{v}" for k, v in sorted(self._failures.items()))
        logger.warning("Price checks for %s had failures in the last 5 minutes: %s", self.product, summary)
        self._failures.clear()
        self._last_summary = now


POLLER_KEY_PREFIX = "__quote_poller__:"


def poller_key(product: str, appkey: Optional[str] = None, paper_trading: Optional[bool] = None) -> str:
    if appkey is None and paper_trading is None:
        return f"{POLLER_KEY_PREFIX}{product}"
    import hashlib

    digest = hashlib.sha256(f"{appkey or ''}".encode()).hexdigest()[:12]
    return f"{POLLER_KEY_PREFIX}{product}:{digest}:{'paper' if paper_trading else 'live'}"


__all__ = [
    "Quote",
    "QuoteResult",
    "QuotePoller",
    "LSQuoteTransport",
    "SymbolNotAdmitted",
    "default_market_open",
    "futures_week_open",
    "poller_key",
    "OK", "SKIPPED", "RATE_LIMITED", "TOKEN_FAILURE", "UNSUPPORTED", "FAILED",
]
