
from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._ta_common import apply_trigger, trigger_field_schema, trigger_locale_ko, TRIGGER_EDGE


BASIS_PREV_CLOSE = "prev_close"
BASIS_TODAY_OPEN = "today_open"
BASIS_BARS_AGO = "bars_ago"
BASES = (BASIS_PREV_CLOSE, BASIS_TODAY_OPEN, BASIS_BARS_AGO)
DIRECTIONS = ("up", "down")

KOREA_PRICE_LIMIT_PERCENT = 30.5
KONEX_PRICE_LIMIT_PERCENT = 15.5

PREV_CLOSE_MAX_GAP_DAYS = 14

_EPS = 1e-9

_SEOUL = "Asia/Seoul"
_NEW_YORK = "America/New_York"
KOREA_EXCHANGES = frozenset({"KRX", "KOSPI", "KOSDAQ", "KONEX", "KSC", "KOE"})
US_STOCK_EXCHANGES = frozenset({
    "81", "82", "83",
    "NYSE", "AMEX", "NASDAQ",
    "뉴욕", "아멕스", "나스닥",
    "NMS", "NGM", "NCM", "NYQ", "ASE",
})
EXCHANGE_TIMEZONES: Dict[str, str] = {
    **{name: _SEOUL for name in KOREA_EXCHANGES},
    **{name: _NEW_YORK for name in US_STOCK_EXCHANGES},
}


PRICE_CHANGE_SCHEMA = PluginSchema(
    id="PriceChange",
    name="Price Change",
    category=PluginCategory.TECHNICAL,
    version="1.0.0",
    description=(
        "Passes a symbol when its price moved by at least `percent` percent from a basis price: the previous "
        "daily close (prev_close), today's daily open (today_open) or the close `lookback_bars` bars ago (bars_ago). "
        "The compared price is the latest bar's close (the current price while the session is open). "
        "prev_close/today_open need daily bars of Korean or US stocks and refuse a latest bar that is not today "
        "(stale_bar), so a run before today's bar exists never passes on yesterday's move. Missing or unusable "
        "data fails the symbol with a reason, never a 0."
    ),
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "basis": {
            "type": "string",
            "default": BASIS_PREV_CLOSE,
            "title": "Basis",
            "description": (
                "prev_close: the previous completed daily bar's close (daily bars, Korean/US stocks). "
                "today_open: today's daily bar open (daily bars, Korean/US stocks). "
                "bars_ago: the close lookback_bars bars before the latest bar (any bar size, all products)."
            ),
            "enum": list(BASES),
        },
        "lookback_bars": {
            "type": "int",
            "default": 1,
            "title": "Bars Ago",
            "description": "For basis=bars_ago: how many bars back the basis close is (1 = the previous bar).",
            "ge": 1,
            "le": 500,
        },
        "direction": {
            "type": "string",
            "default": "up",
            "title": "Direction",
            "description": "up: change >= +percent. down: change <= -percent.",
            "enum": list(DIRECTIONS),
        },
        "percent": {
            "type": "float",
            "default": 3.0,
            "title": "Percent",
            "description": "Size of the move in percent, a positive number (3 = 3%).",
            "gt": 0.0,
            "le": 100.0,
        },
        "max_percent": {
            "type": "float",
            "title": "Max Percent (optional)",
            "description": (
                "Optional upper bound on the size of the move, >= percent (e.g. percent 3 + max_percent 15 = "
                "a 3%..15% rise only). Leave empty for no bound."
            ),
            "gt": 0.0,
            "le": 100.0,
        },
        "trigger": trigger_field_schema(),
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=["open", "high", "low", "volume"],
    tags=["price", "change", "percent", "gap", "momentum"],
    output_fields={
        "change_percent": {"type": "float", "description": "Change from the basis price to the current price, in percent"},
        "base_price": {"type": "float", "description": "Basis price (previous close, today's open or the close N bars ago)"},
        "current_price": {"type": "float", "description": "Latest bar's close (current price while the session is open)"},
        "base_date": {"type": "str", "description": "Date of the bar the basis price comes from"},
        "basis": {"type": "str", "description": "Basis used: prev_close, today_open or bars_ago"},
    },
    locales={
        "ko": {
            "name": "등락률",
            "description": (
                "기준가(전일 종가 / 오늘 시가 / N봉 전 종가) 대비 현재가가 percent% 이상 오르거나 내리면 통과합니다. "
                "전일·시가 기준은 국내주식·미국주식 일봉에서만 쓰며, 마지막 봉이 오늘 봉이 아니면(장 시작 전·휴장일) "
                "어제 등락률로 통과시키지 않습니다. 데이터가 모자라면 0 으로 메우지 않고 사유와 함께 실패합니다."
            ),
            "fields.basis": "기준 (prev_close: 전일 종가, today_open: 오늘 시가, bars_ago: N봉 전 종가)",
            "fields.lookback_bars": "N봉 전 (bars_ago 일 때 몇 봉 전 종가와 비교할지, 1 = 직전 봉)",
            "fields.direction": "방향 (up: +percent% 이상 상승, down: -percent% 이하 하락)",
            "fields.percent": "등락 크기 % (양수, 3 = 3%)",
            "fields.max_percent": "등락 크기 상한 % (선택, 예: 3~15% 급등만)",
            **trigger_locale_ko(),
        },
    },
)


def _price(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _date_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _daily_key(value: Any) -> Optional[str]:
    text = _date_text(value).replace("-", "").replace("/", "")
    if len(text) == 8 and text.isdigit():
        return text
    return None


def _calendar_gap_days(earlier: Any, later: Any) -> Optional[int]:
    a, b = _daily_key(earlier), _daily_key(later)
    if a is None or b is None:
        return None
    try:
        return (datetime.strptime(b, "%Y%m%d") - datetime.strptime(a, "%Y%m%d")).days
    except ValueError:
        return None


def _date_order_key(value: Any) -> str:
    return "".join(ch for ch in _date_text(value) if ch.isdigit())


def _group_rows(
    data: List[Dict[str, Any]], symbol_field: str, exchange_field: str, date_field: str,
) -> Tuple[List[Tuple[str, str]], Dict[Tuple[str, str], List[Dict[str, Any]]]]:
    order: List[Tuple[str, str]] = []
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in data or []:
        if not isinstance(row, dict):
            continue
        sym = row.get(symbol_field)
        if not sym:
            continue
        key = (str(sym), str(row.get(exchange_field) or "UNKNOWN"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)
    for key in order:
        latest: Dict[str, Dict[str, Any]] = {}
        undated: List[Dict[str, Any]] = []
        for row in groups[key]:
            day = _date_order_key(row.get(date_field))
            if day:
                latest[day] = row
            else:
                undated.append(row)
        groups[key] = undated + [latest[day] for day in sorted(latest)]
    return order, groups


def _resolve_targets(
    symbols: Optional[List[Any]],
    order: List[Tuple[str, str]],
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]],
) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
    if not symbols:
        return [(sym, exch, groups[(sym, exch)]) for sym, exch in order]
    by_symbol: Dict[str, Tuple[str, str]] = {}
    for key in order:
        by_symbol.setdefault(key[0], key)
    out: List[Tuple[str, str, List[Dict[str, Any]]]] = []
    for s in symbols:
        if isinstance(s, dict):
            sym = str(s.get("symbol") or "")
            exch = str(s.get("exchange") or "UNKNOWN")
        else:
            sym, exch = str(s), "UNKNOWN"
        if not sym:
            continue
        key = (sym, exch) if (sym, exch) in groups else by_symbol.get(sym)
        if key is None:
            out.append((sym, exch, []))
            continue
        out.append((sym, exch if exch != "UNKNOWN" else key[1], groups[key]))
    return out


def _now_in_zone(context: Any, zone_name: str) -> datetime:
    return datetime.now(ZoneInfo(zone_name))


def _stale_error(context: Any, zone_name: str, last_date: Any) -> Optional[Dict[str, Any]]:
    today = _now_in_zone(context, zone_name).strftime("%Y%m%d")
    if _daily_key(last_date) != today:
        return {"code": "stale_bar", "date": _date_text(last_date), "today": today}
    return None


def _empty_result(error: str, analysis: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "passed_symbols": [],
        "failed_symbols": [],
        "symbol_results": [],
        "values": [],
        "result": False,
        "analysis": {**analysis, "error": error},
    }


def _validate_fields(fields: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, Any]]:
    basis = fields.get("basis", BASIS_PREV_CLOSE)
    basis = basis.strip().lower() if isinstance(basis, str) else basis
    if basis is None or basis == "":
        basis = BASIS_PREV_CLOSE
    direction = fields.get("direction", "up")
    direction = direction.strip().lower() if isinstance(direction, str) else direction
    raw_lookback = fields.get("lookback_bars", 1)
    percent = _number(fields.get("percent", 3.0))
    raw_max = fields.get("max_percent")
    max_percent = None if raw_max is None or raw_max == "" else _number(raw_max)
    cleaned = {
        "basis": basis, "direction": direction, "percent": percent,
        "max_percent": max_percent, "trigger": fields.get("trigger", "state"),
    }
    if basis not in BASES:
        return "invalid_basis", cleaned
    if direction not in DIRECTIONS:
        return "invalid_direction", cleaned
    if percent is None or percent <= 0 or percent > 100:
        return "invalid_percent", cleaned
    if raw_max is not None and raw_max != "":
        if max_percent is None or max_percent > 100 or max_percent < percent:
            return "invalid_max_percent", cleaned
    lookback = _number(raw_lookback)
    if lookback is None or lookback != int(lookback) or not 1 <= int(lookback) <= 500:
        return "invalid_lookback_bars", cleaned
    cleaned["lookback_bars"] = int(lookback)
    return None, cleaned


def _change_at(
    i: int, rows: List[Dict[str, Any]], basis: str, lookback: int,
    close_field: str, open_field: str, date_field: str,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    current = _price(rows[i].get(close_field))
    if basis == BASIS_TODAY_OPEN:
        raw_open = rows[i].get(open_field)
        base = _price(raw_open)
        if base is None:
            return ("missing_open" if raw_open is None or _number(raw_open) is None or _number(raw_open) <= 0
                    else "invalid_base_price"), None
        base_row = rows[i]
    else:
        back = 1 if basis == BASIS_PREV_CLOSE else lookback
        j = i - back
        if j < 0:
            return "insufficient_data", None
        base_row = rows[j]
        base_key = _date_order_key(base_row.get(date_field))
        current_key = _date_order_key(rows[i].get(date_field))
        if base_key and current_key and base_key >= current_key:
            return "base_not_before_current", None
        if basis == BASIS_PREV_CLOSE:
            gap = _calendar_gap_days(base_row.get(date_field), rows[i].get(date_field))
            if gap is not None and gap > PREV_CLOSE_MAX_GAP_DAYS:
                return "basis_gap_too_long", None
        base = _price(base_row.get(close_field))
        if base is None:
            return "invalid_base_price", None
    if current is None:
        return "invalid_current_price", None
    change = (current - base) / base * 100.0
    if not math.isfinite(change):
        return "invalid_current_price", None
    return None, {
        "change_percent": change,
        "base_price": base,
        "current_price": current,
        "base_date": _date_text(base_row.get(date_field)),
    }


ENTRY_SIGNAL = "buy"


def _price_limit_percent(exch_key: str) -> Optional[float]:
    if exch_key == "KONEX":
        return KONEX_PRICE_LIMIT_PERCENT
    if exch_key in KOREA_EXCHANGES:
        return KOREA_PRICE_LIMIT_PERCENT
    return None


def _meets(change: float, direction: str, percent: float, max_percent: Optional[float]) -> bool:
    if direction == "up":
        if change < percent - _EPS:
            return False
        return max_percent is None or change <= max_percent + _EPS
    if change > -percent + _EPS:
        return False
    return max_percent is None or change >= -max_percent - _EPS


async def price_change_condition(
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
    error, cfg = _validate_fields(fields)
    analysis: Dict[str, Any] = {
        "indicator": "PriceChange",
        "basis": cfg["basis"],
        "direction": cfg["direction"],
        "percent": cfg["percent"],
    }
    if cfg.get("max_percent") is not None:
        analysis["max_percent"] = cfg["max_percent"]
    if cfg["basis"] == BASIS_BARS_AGO and "lookback_bars" in cfg:
        analysis["lookback_bars"] = cfg["lookback_bars"]

    if not data or not isinstance(data, list):
        return _empty_result("No data provided", analysis)

    order, groups = _group_rows(data, symbol_field, exchange_field, date_field)
    targets = _resolve_targets(symbols, order, groups)

    passed: List[Dict[str, str]] = []
    failed: List[Dict[str, str]] = []
    symbol_results: List[Dict[str, Any]] = []
    values: List[Dict[str, Any]] = []

    if error is not None:
        for sym, exch, _rows in targets:
            failed.append({"symbol": sym, "exchange": exch})
            symbol_results.append({"symbol": sym, "exchange": exch, "change_percent": None, "error": error})
            values.append({"symbol": sym, "exchange": exch, "time_series": []})
        analysis["error"] = error
        return {
            "passed_symbols": passed, "failed_symbols": failed, "symbol_results": symbol_results,
            "values": values, "result": False, "analysis": analysis,
        }

    basis = cfg["basis"]
    direction = cfg["direction"]
    percent = cfg["percent"]
    max_percent = cfg["max_percent"]
    lookback = cfg["lookback_bars"]
    trigger = cfg["trigger"]
    edge = trigger == TRIGGER_EDGE
    daily_basis = basis in (BASIS_PREV_CLOSE, BASIS_TODAY_OPEN)

    for sym, exch, rows in targets:
        sym_dict = {"symbol": sym, "exchange": exch}
        exch_key = str(exch).strip().upper()
        limit = _price_limit_percent(exch_key) if basis == BASIS_PREV_CLOSE else None

        def fail(code: str, **extra: Any) -> None:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": sym, "exchange": exch, "change_percent": None, "basis": basis, "error": code, **extra,
            })

        time_series: List[Dict[str, Any]] = []
        all_daily = bool(rows) and all(_daily_key(r.get(date_field)) for r in rows)
        if rows and (not daily_basis or all_daily):
            for i, row in enumerate(rows):
                code, val = _change_at(i, rows, basis, lookback, close_field, open_field, date_field)
                if code is not None:
                    continue
                change = val["change_percent"]
                in_limit = limit is None or abs(change) <= limit
                hit = in_limit and _meets(change, direction, percent, max_percent)
                time_series.append({
                    date_field: row.get(date_field),
                    open_field: row.get(open_field),
                    high_field: row.get(high_field),
                    low_field: row.get(low_field),
                    close_field: row.get(close_field),
                    volume_field: row.get(volume_field),
                    "change_percent": round(change, 4),
                    "base_price": val["base_price"],
                    "signal": ENTRY_SIGNAL if hit else None,
                    "side": "long",
                })
        values.append({"symbol": sym, "exchange": exch, "time_series": time_series})

        if not rows:
            fail("no_data")
            continue

        if basis == BASIS_PREV_CLOSE:
            need = 2
        elif basis == BASIS_TODAY_OPEN:
            need = 1
        else:
            need = lookback + 1
        if edge:
            need += 1
        if len(rows) < need:
            fail("insufficient_data", need_bars=need, got_bars=len(rows))
            continue

        last_date = rows[-1].get(date_field)
        if daily_basis:
            check_rows = rows[-need:]
            if not all(_daily_key(r.get(date_field)) for r in check_rows):
                fail("basis_needs_daily_bars", date=_date_text(last_date))
                continue
            zone_name = EXCHANGE_TIMEZONES.get(exch_key)
            if zone_name is None:
                fail("basis_unsupported_exchange")
                continue
            stale = _stale_error(context, zone_name, last_date)
            if stale is not None:
                fail(stale.pop("code"), **stale)
                continue
        else:
            zone_name = EXCHANGE_TIMEZONES.get(exch_key)
            if zone_name is not None and _daily_key(last_date):
                stale = _stale_error(context, zone_name, last_date)
                if stale is not None:
                    fail(stale.pop("code"), **stale)
                    continue

        code, val = _change_at(len(rows) - 1, rows, basis, lookback, close_field, open_field, date_field)
        if code is not None:
            fail(code, date=_date_text(last_date))
            continue
        change = val["change_percent"]
        if limit is not None and abs(change) > limit:
            fail("outside_price_limit", date=_date_text(last_date), raw_change_percent=round(change, 4))
            continue

        state_now = _meets(change, direction, percent, max_percent)
        state_prev: Optional[bool] = None
        if edge:
            prev_code, prev_val = _change_at(
                len(rows) - 2, rows, basis, lookback, close_field, open_field, date_field)
            if prev_code is not None:
                fail(prev_code, date=_date_text(last_date), edge_previous_bar=True)
                continue
            state_prev = _meets(prev_val["change_percent"], direction, percent, max_percent)

        symbol_results.append({
            "symbol": sym,
            "exchange": exch,
            "change_percent": round(change, 4),
            "base_price": val["base_price"],
            "current_price": val["current_price"],
            "base_date": val["base_date"],
            "date": _date_text(last_date),
            "basis": basis,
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


__all__ = [
    "price_change_condition",
    "PRICE_CHANGE_SCHEMA",
    "EXCHANGE_TIMEZONES",
    "KOREA_EXCHANGES",
    "US_STOCK_EXCHANGES",
    "KOREA_PRICE_LIMIT_PERCENT",
    "KONEX_PRICE_LIMIT_PERCENT",
]
