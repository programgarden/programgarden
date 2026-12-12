from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Iterable, Optional

READ_SPACING_SECONDS = 2.0
READ_TIMEOUT_SECONDS = 20.0
RETRY_UNRESOLVED_SECONDS = 300.0
SOURCE_TR = "o3105"

_sleep = asyncio.sleep
_monotonic = time.monotonic


class _RunExchangeCache:

    __slots__ = ("exchanges", "unresolved_at", "tick_sizes", "lock")

    def __init__(self) -> None:
        self.exchanges: Dict[str, str] = {}
        self.unresolved_at: Dict[str, float] = {}
        self.tick_sizes: Dict[str, float] = {}
        self.lock = asyncio.Lock()


def _run_cache(context: Any) -> _RunExchangeCache:
    cache = getattr(context, "_futures_exchange_cache", None)
    if not isinstance(cache, _RunExchangeCache):
        cache = _RunExchangeCache()
        setattr(context, "_futures_exchange_cache", cache)
    return cache


def exchange_from_contract_detail(response: Any, symbol: str) -> Optional[str]:
    if (
        getattr(response, "status_code", None) != 200
        or getattr(response, "error_msg", None)
        or getattr(response, "rsp_cd", None) != "00000"
    ):
        return None
    block = getattr(response, "block", None)
    fields = getattr(block, "model_fields_set", None)
    if block is None or not isinstance(fields, (set, frozenset)) or not {"Symbol", "ExchCd"} <= fields:
        return None
    echoed, exchange = getattr(block, "Symbol", None), getattr(block, "ExchCd", None)
    if not isinstance(echoed, str) or echoed.strip() != symbol or not isinstance(exchange, str):
        return None
    return exchange.strip() or None


def tick_size_from_contract_detail(response: Any, symbol: str) -> Optional[float]:
    if (
        getattr(response, "status_code", None) != 200
        or getattr(response, "error_msg", None)
        or getattr(response, "rsp_cd", None) != "00000"
    ):
        return None
    block = getattr(response, "block", None)
    fields = getattr(block, "model_fields_set", None)
    if block is None or not isinstance(fields, (set, frozenset)) or not {"Symbol", "UntPrc"} <= fields:
        return None
    echoed = getattr(block, "Symbol", None)
    if not isinstance(echoed, str) or echoed.strip() != symbol:
        return None
    try:
        tick = float(getattr(block, "UntPrc"))
    except (TypeError, ValueError):
        return None
    import math
    return tick if math.isfinite(tick) and tick > 0 else None


async def _read_exchange(ls: Any, symbol: str) -> tuple[Optional[str], Optional[float]]:
    from programgarden_finance.ls.overseas_futureoption.market.o3105.blocks import O3105InBlock

    try:
        response = await asyncio.wait_for(
            ls.overseas_futureoption().market().o3105(body=O3105InBlock(symbol=symbol)).req_async(),
            timeout=READ_TIMEOUT_SECONDS,
        )
    except Exception:
        return None, None
    return exchange_from_contract_detail(response, symbol), tick_size_from_contract_detail(response, symbol)


async def resolve_contract_exchanges(
    ls: Any, symbols: Iterable[str], context: Any, node_id: str,
) -> Dict[str, Optional[str]]:
    wanted = [symbol for symbol in dict.fromkeys(symbols) if isinstance(symbol, str) and symbol]
    if not wanted:
        return {}
    cache = _run_cache(context)
    async with cache.lock:
        for symbol in wanted:
            if symbol in cache.exchanges:
                continue
            last_read = cache.unresolved_at.get(symbol)
            if last_read is not None:
                wait = RETRY_UNRESOLVED_SECONDS - (_monotonic() - last_read)
                if wait > 0:
                    context.log(
                        "debug",
                        f"Futures exchange for {symbol} is still unavailable; the next {SOURCE_TR} "
                        f"read is allowed in {int(wait) + 1} s",
                        node_id,
                    )
                    continue
            await _sleep(READ_SPACING_SECONDS)
            started = _monotonic()
            exchange, tick_size = await _read_exchange(ls, symbol)
            if tick_size is not None:
                cache.tick_sizes[symbol] = tick_size
            if exchange is not None:
                cache.exchanges[symbol] = exchange
                cache.unresolved_at.pop(symbol, None)
                continue
            cache.unresolved_at[symbol] = started
            context.log(
                "warning",
                f"Futures exchange for {symbol} is unavailable ({SOURCE_TR} gave no matching "
                f"exchange code); the row's exchange is left empty and {SOURCE_TR} is read again "
                f"on a later node execution after {int(RETRY_UNRESOLVED_SECONDS // 60)} minutes",
                node_id,
            )
        return {symbol: cache.exchanges.get(symbol) for symbol in wanted}


def resolved_tick_sizes(context: Any, symbols: Iterable[str]) -> Dict[str, float]:
    cache = getattr(context, "_futures_exchange_cache", None)
    if not isinstance(cache, _RunExchangeCache):
        return {}
    out: Dict[str, float] = {}
    for symbol in symbols:
        if isinstance(symbol, str) and symbol in cache.tick_sizes:
            out[symbol] = cache.tick_sizes[symbol]
    return out
