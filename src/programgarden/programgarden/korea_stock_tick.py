from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Dict, Iterable, Optional

__all__ = ["regular_tick", "etf_etn_tick", "korea_stock_tick",
           "classify_instrument", "resolve_korea_instrument_types"]

_BANDS = (
    (2_000, 1),
    (5_000, 5),
    (20_000, 10),
    (50_000, 50),
    (200_000, 100),
    (500_000, 500),
    (None, 1_000),
)

_ELW_TYPES = frozenset({"elw"})
_ETF_ETN_TYPES = frozenset({"etf", "etn", "etp"})
_ELW_TICK = 5
_ETF_ETN_SUB_2000_TICK = 1
_ETF_ETN_TICK = 5
_ETF_ETN_SUB_2000_BOUND = 2_000


def _price(value) -> Optional[float]:
    try:
        p = float(value)
    except (TypeError, ValueError):
        return None
    if not (p > 0) or p != p or p in (float("inf"), float("-inf")):
        return None
    return p


def regular_tick(price: float) -> Optional[int]:
    p = _price(price)
    if p is None:
        return None
    for bound, tick in _BANDS:
        if bound is None or p < bound:
            return tick
    return _BANDS[-1][1]


def etf_etn_tick(price: float) -> Optional[int]:
    p = _price(price)
    if p is None:
        return None
    return _ETF_ETN_SUB_2000_TICK if p < _ETF_ETN_SUB_2000_BOUND else _ETF_ETN_TICK


def korea_stock_tick(entry_price: float, instrument_type: Optional[str] = None) -> Optional[int]:
    p = _price(entry_price)
    if p is None:
        return None
    itype = str(instrument_type or "").strip().lower()
    if itype in _ETF_ETN_TYPES:
        return etf_etn_tick(p)
    if itype in _ELW_TYPES:
        return _ELW_TICK
    if itype:
        return regular_tick(p)
    candidates = {regular_tick(p), etf_etn_tick(p), _ELW_TICK}
    return next(iter(candidates)) if len(candidates) == 1 else None


_MASTER_MARKETS = ("1", "2")
READ_TIMEOUT_SECONDS = 20.0
RETRY_UNRESOLVED_SECONDS = 600.0
_ETN_RANGE_CODE = re.compile(r"[567][0-9]{5}")
_CODE = re.compile(r"[0-9A-Z]{6}")

_monotonic = time.monotonic


def classify_instrument(etfchk: Any, symbol: Any) -> Optional[str]:
    code = str(symbol or "").strip().upper()
    if not _CODE.fullmatch(code):
        return None
    flag = etfchk.strip() if isinstance(etfchk, str) else None
    if flag == "1":
        return "etf"
    if flag == "0":
        return None if _ETN_RANGE_CODE.fullmatch(code) else "stock"
    return None


class _RunMasterCache:

    __slots__ = ("flags", "failed_at", "lock")

    def __init__(self) -> None:
        self.flags: Dict[str, Dict[str, str]] = {}
        self.failed_at: Dict[str, float] = {}
        self.lock = asyncio.Lock()


def _run_cache(context: Any) -> _RunMasterCache:
    cache = getattr(context, "_korea_stock_master_cache", None)
    if not isinstance(cache, _RunMasterCache):
        cache = _RunMasterCache()
        setattr(context, "_korea_stock_master_cache", cache)
    return cache


def flags_from_master(response: Any) -> Optional[Dict[str, str]]:
    if (
        getattr(response, "status_code", None) != 200
        or getattr(response, "error_msg", None)
        or getattr(response, "rsp_cd", None) != "00000"
    ):
        return None
    rows = getattr(response, "block", None)
    if not isinstance(rows, list) or not rows:
        return None
    flags: Dict[str, str] = {}
    conflicting = set()
    for row in rows:
        code = getattr(row, "shcode", None)
        flag = getattr(row, "etfchk", None)
        if not isinstance(code, str) or not isinstance(flag, str):
            continue
        code = code.strip().upper()
        if code in flags and flags[code] != flag:
            conflicting.add(code)
        flags[code] = flag
    for code in conflicting:
        flags.pop(code, None)
    return flags or None


async def _read_master(ls: Any, market: str) -> Optional[Dict[str, str]]:
    from programgarden_finance.ls.korea_stock.market.t9945.blocks import T9945InBlock

    try:
        response = await asyncio.wait_for(
            ls.korea_stock().market().t9945(body=T9945InBlock(gubun=market)).req_async(),
            timeout=READ_TIMEOUT_SECONDS,
        )
    except Exception:
        return None
    return flags_from_master(response)


async def resolve_korea_instrument_types(
    ls: Any, rows: Iterable[dict], context: Any, node_id: str,
) -> Dict[str, str]:
    wanted = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip().upper()
        if not symbol or korea_stock_tick(row.get("avg_price"), None) is not None:
            continue
        wanted.append(symbol)
    if not wanted:
        return {}
    cache = _run_cache(context)
    async with cache.lock:
        for market in _MASTER_MARKETS:
            if market in cache.flags:
                continue
            failed = cache.failed_at.get(market)
            if failed is not None and (RETRY_UNRESOLVED_SECONDS - (_monotonic() - failed)) > 0:
                continue
            started = _monotonic()
            flags = await _read_master(ls, market)
            if flags is None:
                cache.failed_at[market] = started
            else:
                cache.flags[market] = flags
                cache.failed_at.pop(market, None)
        types: Dict[str, str] = {}
        for symbol in wanted:
            seen = {flags[symbol] for flags in cache.flags.values() if symbol in flags}
            if len(seen) != 1:
                continue
            kind = classify_instrument(next(iter(seen)), symbol)
            if kind is not None:
                types[symbol] = kind
        return types
