
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any, Optional, Union

Qty = Union[int, float]

__all__ = [
    "Qty",
    "coerce_qty",
    "coerce_number",
    "preserve_qty",
    "half_position_qty",
    "partial_sell_qty",
    "below_broker_lot",
]


def coerce_qty(value: Any) -> Optional[float]:
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def coerce_number(value: Any) -> Optional[float]:
    return coerce_qty(value)


def preserve_qty(value: Any) -> Optional[Qty]:
    f = coerce_qty(value)
    if f is None:
        return None
    return int(f) if f.is_integer() else f


def half_position_qty(value: Any) -> Optional[Qty]:
    qty = coerce_qty(value)
    if qty is None or qty <= 0:
        return None
    half = min(qty / 2, qty)
    return int(half) if half.is_integer() else half


def partial_sell_qty(
    original_qty: Any, sell_pct: Any, held_qty: Any
) -> Optional[Qty]:
    base = coerce_qty(original_qty)
    pct = coerce_qty(sell_pct)
    held = coerce_qty(held_qty)
    if base is None or pct is None or held is None:
        return None

    qty = min(base * pct / 100, held)
    if qty <= 0:
        return 0
    return int(qty) if float(qty).is_integer() else qty


def below_broker_lot(value: Any) -> bool:
    f = coerce_qty(value)
    if f is None:
        return False
    return 0 < f < 1
