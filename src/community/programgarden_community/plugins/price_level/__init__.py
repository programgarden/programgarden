
from __future__ import annotations

from typing import Any, Dict, List, Optional

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._ta_common import apply_trigger, trigger_field_schema, trigger_locale_ko, TRIGGER_EDGE
from ..price_change import (
    EXCHANGE_TIMEZONES,
    _daily_key,
    _date_text,
    _group_rows,
    _price,
    _resolve_targets,
    _stale_error,
)


LEVEL_DIRECTIONS = ("above", "below")
ENTRY_SIGNAL = "buy"


PRICE_LEVEL_SCHEMA = PluginSchema(
    id="PriceLevel",
    name="Price Level",
    category=PluginCategory.TECHNICAL,
    version="1.0.0",
    description=(
        "Passes a symbol when its latest close (the current price while the session is open) is at or above "
        "(above) or at or below (below) a fixed price. The price is compared as given: no split adjustment. "
        "On daily bars of Korean or US stocks a latest bar that is not the exchange's today fails with "
        "stale_bar, so a run before today's bar exists never passes on yesterday's close. Missing or unusable "
        "data fails the symbol with a reason."
    ),
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "price": {
            "type": "float",
            "title": "Price",
            "description": "The price to compare with, in the symbol's own currency and quote (a positive number).",
            "gt": 0.0,
        },
        "direction": {
            "type": "string",
            "default": "below",
            "title": "Direction",
            "description": "above: latest close >= price. below: latest close <= price.",
            "enum": list(LEVEL_DIRECTIONS),
        },
        "trigger": trigger_field_schema(),
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=["open", "high", "low", "volume"],
    tags=["price", "level", "threshold"],
    output_fields={
        "price_level": {"type": "float", "description": "The configured price"},
        "current_price": {"type": "float", "description": "Latest bar's close (current price while the session is open)"},
        "distance_percent": {"type": "float", "description": "(current_price - price_level) / price_level, in percent"},
    },
    locales={
        "ko": {
            "name": "가격 수준",
            "description": (
                "현재가(마지막 봉 종가)가 정한 가격 이상(above)·이하(below)이면 통과합니다. "
                "가격은 그대로 비교하며 액면분할을 자동 보정하지 않습니다. 데이터가 모자라면 사유와 함께 실패합니다."
            ),
            "fields.price": "비교할 가격 (그 종목 통화·호가 기준, 양수)",
            "fields.direction": "방향 (above: 가격 이상, below: 가격 이하)",
            **trigger_locale_ko(),
        },
    },
)


def _meets(close: float, direction: str, level: float) -> bool:
    return close >= level if direction == "above" else close <= level


async def price_level_condition(
    data: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_mapping: Optional[Dict[str, str]] = None,
    symbols: Optional[List[Dict[str, str]]] = None,
    context: Any = None,
) -> Dict[str, Any]:
    mapping = field_mapping or {}
    close_field = mapping.get("close_field", "close")
    open_field = mapping.get("open_field", "open")
    high_field = mapping.get("high_field", "high")
    low_field = mapping.get("low_field", "low")
    volume_field = mapping.get("volume_field", "volume")
    date_field = mapping.get("date_field", "date")
    symbol_field = mapping.get("symbol_field", "symbol")
    exchange_field = mapping.get("exchange_field", "exchange")

    fields = fields or {}
    level = _price(fields.get("price"))
    direction = fields.get("direction", "below")
    direction = direction.strip().lower() if isinstance(direction, str) else direction
    trigger = fields.get("trigger", "state")
    analysis: Dict[str, Any] = {"indicator": "PriceLevel", "price": level, "direction": direction}

    error: Optional[str] = None
    if level is None:
        error = "invalid_price_level"
    elif direction not in LEVEL_DIRECTIONS:
        error = "invalid_direction"

    if not data or not isinstance(data, list):
        return {
            "passed_symbols": [], "failed_symbols": [], "symbol_results": [], "values": [],
            "result": False, "analysis": {**analysis, "error": "No data provided"},
        }

    order, groups = _group_rows(data, symbol_field, exchange_field, date_field)
    targets = _resolve_targets(symbols, order, groups)

    passed: List[Dict[str, str]] = []
    failed: List[Dict[str, str]] = []
    symbol_results: List[Dict[str, Any]] = []
    values: List[Dict[str, Any]] = []

    if error is not None:
        for sym, exch, _rows in targets:
            failed.append({"symbol": sym, "exchange": exch})
            symbol_results.append({"symbol": sym, "exchange": exch, "current_price": None, "error": error})
            values.append({"symbol": sym, "exchange": exch, "time_series": []})
        analysis["error"] = error
        return {
            "passed_symbols": passed, "failed_symbols": failed, "symbol_results": symbol_results,
            "values": values, "result": False, "analysis": analysis,
        }

    edge = trigger == TRIGGER_EDGE
    for sym, exch, rows in targets:
        sym_dict = {"symbol": sym, "exchange": exch}

        def fail(code: str, **extra: Any) -> None:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": sym, "exchange": exch, "price_level": level, "current_price": None,
                "error": code, **extra,
            })

        time_series: List[Dict[str, Any]] = []
        for row in rows:
            close = _price(row.get(close_field))
            if close is None:
                continue
            time_series.append({
                date_field: row.get(date_field),
                open_field: row.get(open_field),
                high_field: row.get(high_field),
                low_field: row.get(low_field),
                close_field: row.get(close_field),
                volume_field: row.get(volume_field),
                "price_level": level,
                "signal": ENTRY_SIGNAL if _meets(close, direction, level) else None,
                "side": "long",
            })
        values.append({"symbol": sym, "exchange": exch, "time_series": time_series})

        if not rows:
            fail("no_data")
            continue
        need = 2 if edge else 1
        if len(rows) < need:
            fail("insufficient_data", need_bars=need, got_bars=len(rows))
            continue
        last_date = _date_text(rows[-1].get(date_field))
        zone_name = EXCHANGE_TIMEZONES.get(str(exch).strip().upper())
        if zone_name is not None and _daily_key(rows[-1].get(date_field)):
            stale = _stale_error(context, zone_name, rows[-1].get(date_field))
            if stale is not None:
                fail(stale.pop("code"), **stale)
                continue
        close = _price(rows[-1].get(close_field))
        if close is None:
            fail("invalid_current_price", date=last_date)
            continue
        state_now = _meets(close, direction, level)
        state_prev: Optional[bool] = None
        if edge:
            prev_close = _price(rows[-2].get(close_field))
            if prev_close is None:
                fail("invalid_current_price", date=last_date, edge_previous_bar=True)
                continue
            state_prev = _meets(prev_close, direction, level)

        symbol_results.append({
            "symbol": sym,
            "exchange": exch,
            "price_level": level,
            "current_price": close,
            "distance_percent": round((close - level) / level * 100.0, 4),
            "date": last_date,
        })
        if apply_trigger(state_now, state_prev, trigger):
            passed.append(sym_dict)
        else:
            failed.append(sym_dict)

    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "values": values,
        "result": len(passed) > 0,
        "analysis": analysis,
    }


__all__ = ["price_level_condition", "PRICE_LEVEL_SCHEMA"]
