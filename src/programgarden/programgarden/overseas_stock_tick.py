from __future__ import annotations

import asyncio
import math
import time
from typing import Any, Dict, Iterable, Optional

READ_SPACING_SECONDS = 2.0
READ_TIMEOUT_SECONDS = 20.0
RETRY_UNRESOLVED_SECONDS = 300.0
SOURCE_TR = "g3104"
_EXCHANGE_CODES = {"NASDAQ": "82", "NYSE": "81", "AMEX": "81"}
_US_INCREMENTS_AT_OR_ABOVE_1 = (0.01, 0.005)
_US_INCREMENT_BELOW_1 = 0.0001
_SCALE_REL_TOL = 1e-9

_sleep = asyncio.sleep
_monotonic = time.monotonic


class _RunStockTickCache:

    __slots__ = ("ticks", "unresolved_at", "lock")

    def __init__(self) -> None:
        self.ticks: Dict[str, float] = {}
        self.unresolved_at: Dict[str, float] = {}
        self.lock = asyncio.Lock()


def _run_cache(context: Any) -> _RunStockTickCache:
    cache = getattr(context, "_overseas_stock_tick_cache", None)
    if not isinstance(cache, _RunStockTickCache):
        cache = _RunStockTickCache()
        setattr(context, "_overseas_stock_tick_cache", cache)
    return cache


def _exchcd_for(exchange: Any, exchange_code: Any) -> Optional[str]:
    code = str(exchange_code or "").strip()
    if code in ("81", "82"):
        return code
    mapped = _EXCHANGE_CODES.get(str(exchange or "").strip().upper())
    return mapped


def tick_from_symbol_detail(response: Any, symbol: str, reference_price: Optional[float]) -> Optional[float]:
    if (
        getattr(response, "status_code", None) != 200
        or getattr(response, "error_msg", None)
        or getattr(response, "rsp_cd", None) != "00000"
    ):
        return None
    block = getattr(response, "block", None)
    fields = getattr(block, "model_fields_set", None)
    if block is None or not isinstance(fields, (set, frozenset)) or not {"symbol", "untprc"} <= fields:
        return None
    echoed = getattr(block, "symbol", None)
    if not isinstance(echoed, str) or echoed.strip().upper() != str(symbol).strip().upper():
        return None
    try:
        tick = float(getattr(block, "untprc"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(tick) or tick <= 0:
        return None
    try:
        ref = float(reference_price) if reference_price is not None else None
    except (TypeError, ValueError):
        ref = None
    if ref is None or not math.isfinite(ref) or ref <= 0:
        return None
    expected = _US_INCREMENTS_AT_OR_ABOVE_1 if ref >= 1.0 else (_US_INCREMENT_BELOW_1,)
    if any(math.isclose(tick, inc, rel_tol=_SCALE_REL_TOL, abs_tol=0.0) for inc in expected):
        return tick
    return None


async def _read_tick(ls: Any, exchcd: str, symbol: str, reference_price: Optional[float]) -> Optional[float]:
    from programgarden_finance.ls.overseas_stock.market.g3104.blocks import G3104InBlock

    try:
        body = G3104InBlock(delaygb="R", keysymbol=f"{exchcd}{symbol}", exchcd=exchcd, symbol=symbol)
        response = await asyncio.wait_for(
            ls.overseas_stock().market().g3104(body=body).req_async(), timeout=READ_TIMEOUT_SECONDS,
        )
    except Exception:
        return None
    return tick_from_symbol_detail(response, symbol, reference_price)


async def resolve_stock_tick_sizes(
    ls: Any, rows: Iterable[dict], context: Any, node_id: str,
) -> Dict[str, float]:
    cache = _run_cache(context)
    wanted: list = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        exchcd = _exchcd_for(row.get("exchange"), row.get("exchange_code"))
        if not symbol or exchcd is None:
            continue
        ref = row.get("current_price") or row.get("price") or row.get("avg_price")
        wanted.append((symbol, exchcd, ref))
    async with cache.lock:
        for symbol, exchcd, ref in wanted:
            if symbol in cache.ticks:
                continue
            last_read = cache.unresolved_at.get(symbol)
            if last_read is not None and (RETRY_UNRESOLVED_SECONDS - (_monotonic() - last_read)) > 0:
                continue
            await _sleep(READ_SPACING_SECONDS)
            started = _monotonic()
            tick = await _read_tick(ls, exchcd, symbol, ref)
            if tick is not None:
                cache.ticks[symbol] = tick
                cache.unresolved_at.pop(symbol, None)
            else:
                cache.unresolved_at[symbol] = started
        return {symbol: cache.ticks[symbol] for symbol, _, _ in wanted if symbol in cache.ticks}
