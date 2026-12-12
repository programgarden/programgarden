
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence


def sanitize(x: Any, ndigits: Optional[int] = 6) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    if ndigits is not None:
        return round(v, ndigits)
    return v


def group_by_symbol(
    data: Sequence[Dict[str, Any]],
    symbol_field: str = "symbol",
    exchange_field: str = "exchange",
    date_field: str = "date",
) -> List[Dict[str, Any]]:
    order: List = []
    groups: Dict = {}
    for row in data or []:
        if not isinstance(row, dict):
            continue
        sym = row.get(symbol_field)
        if not sym:
            continue
        exch = row.get(exchange_field, "UNKNOWN")
        key = (sym, exch)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    result: List[Dict[str, Any]] = []
    for sym, exch in order:
        rows_sorted = sorted(groups[(sym, exch)], key=lambda r: r.get(date_field, ""))
        result.append({"symbol": sym, "exchange": exch, "rows": rows_sorted})
    return result


def ema(seq: Sequence[float], n: int) -> List[float]:
    if not seq:
        return []
    k = 2.0 / (n + 1.0)
    out = [float(seq[0])]
    prev = out[0]
    for x in seq[1:]:
        prev = (float(x) - prev) * k + prev
        out.append(prev)
    return out


def rma(seq: Sequence[float], n: int) -> List[float]:
    if not seq:
        return []
    if n <= 0:
        n = 1
    alpha = 1.0 / n
    out = [float(seq[0])]
    prev = out[0]
    for x in seq[1:]:
        prev = alpha * float(x) + (1.0 - alpha) * prev
        out.append(prev)
    return out


def rolling(seq: Sequence[float], n: int) -> List[List[float]]:
    if n <= 0 or len(seq) < n:
        return []
    return [list(seq[i - n + 1 : i + 1]) for i in range(n - 1, len(seq))]


def stochastic(values: Sequence[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i < period - 1:
            out.append(None)
            continue
        window = values[i - period + 1 : i + 1]
        lo = min(window)
        hi = max(window)
        if hi == lo:
            out.append(None)
        else:
            out.append((float(values[i]) - lo) / (hi - lo) * 100.0)
    return out


TRIGGER_STATE = "state"
TRIGGER_EDGE = "edge"


def apply_trigger(
    passed_now: bool,
    passed_prev: Optional[bool],
    trigger: Optional[str],
) -> bool:
    if trigger == TRIGGER_EDGE:
        if passed_prev is None:
            return False
        return bool(passed_now) and not bool(passed_prev)
    return bool(passed_now)


def trigger_field_schema() -> Dict[str, Any]:
    return {
        "type": "string",
        "default": TRIGGER_STATE,
        "title": "Signal Trigger",
        "description": (
            "state: the condition holds on the latest bar (fires every bar while "
            "true — the long-standing default). edge: fires only on the bar the "
            "condition first becomes true (a fresh cross / breakout / threshold "
            "entry), so an order gated on passed_symbols fires once per event "
            "instead of every bar."
        ),
        "enum": [TRIGGER_STATE, TRIGGER_EDGE],
    }


def trigger_locale_ko() -> Dict[str, str]:
    return {
        "fields.trigger": (
            "신호 방식 — state: 최신 봉에서 조건이 충족된 '동안' 계속 신호(조건이 유지되는 "
            "한 매 봉 발동, 기존 기본값). edge: 조건이 '처음 충족되는' 봉에서만 신호(갓 "
            "발생한 교차/돌파/기준선 진입). 주문을 passed_symbols에 연결할 때 edge는 "
            "사건마다 한 번, state는 매 봉 발동됩니다."
        ),
    }


__all__ = [
    "sanitize",
    "group_by_symbol",
    "ema",
    "rma",
    "rolling",
    "stochastic",
    "apply_trigger",
    "trigger_field_schema",
    "trigger_locale_ko",
    "TRIGGER_STATE",
    "TRIGGER_EDGE",
]
