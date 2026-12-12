from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Optional, Tuple

from ._position_qty import coerce_number

__all__ = [
    "direction_of",
    "entry_price_of",
    "tick_size_of",
    "ticks_arg",
    "evaluate_tick_exit",
]


def direction_of(pos_data: Dict[str, Any]) -> str:
    direction = str(pos_data.get("direction") or "").strip().lower()
    if direction in ("long", "short"):
        return direction
    return "short" if str(pos_data.get("close_side") or "").strip().lower() == "buy" else "long"


def entry_price_of(pos_data: Dict[str, Any]) -> Tuple[Optional[float], Optional[str], Any]:
    for key in ("avg_price", "entry_price", "average_price"):
        raw = pos_data.get(key)
        if raw is None:
            continue
        val = coerce_number(raw)
        if val is not None and val > 0:
            return val, key, raw
        return None, key, raw
    return None, None, None


def tick_size_of(pos_data: Dict[str, Any]) -> Tuple[Optional[float], Any]:
    raw = pos_data.get("tick_size")
    if raw is None:
        return None, None
    val = coerce_number(raw)
    if val is None or not math.isfinite(val) or val <= 0:
        return None, raw
    return val, raw


def ticks_arg(fields: Dict[str, Any], *keys: str) -> Tuple[Optional[float], Optional[str]]:
    for key in keys:
        if key in fields and fields[key] is not None:
            return fields[key], key
    return None, None


def validate_ticks(value: Any, field_name: str, plugin: str) -> float:
    try:
        ticks = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{plugin}: '{field_name}' must be a number of ticks, got {value!r}.")
    if not math.isfinite(ticks) or ticks <= 0:
        raise ValueError(
            f"{plugin}: '{field_name}' must be a positive number of ticks (e.g. 20 = 20 ticks from the entry price). "
            f"Got {ticks}."
        )
    return ticks


def evaluate_tick_exit(pos_data: Dict[str, Any], ticks: float, kind: str) -> Dict[str, Any]:
    direction = direction_of(pos_data)
    is_short = direction == "short"

    tick_size, raw_tick = tick_size_of(pos_data)
    if tick_size is None:
        return {"skip": True, "direction": direction, "reason": (
            "호가단위(tick_size)를 읽을 수 없어 틱 거리 종료를 평가하지 못함 "
            + (f"(tick_size={raw_tick!r})" if raw_tick is not None
               else "(이 포지션에 호가단위가 없음 — 해외선물 계좌 조회가 종목 호가단위를 제공하지 못했거나, "
                    "실시간 추적 포지션이라 호가단위가 없음)"))}

    entry_price, entry_key, raw_entry = entry_price_of(pos_data)
    if entry_price is None:
        return {"skip": True, "direction": direction, "reason": (
            "진입가(평단)를 읽을 수 없어 틱 거리 종료를 평가하지 못함 "
            + (f"({entry_key}={raw_entry!r})" if entry_key is not None
               else "(avg_price / entry_price / average_price 모두 없음)"))}

    raw_current = pos_data.get("current_price", pos_data.get("price"))
    current_price = coerce_number(raw_current)
    if current_price is None:
        return {"skip": True, "direction": direction, "reason": (
            f"현재가를 읽을 수 없어 틱 거리 종료를 평가하지 못함 (current_price={raw_current!r})")}

    try:
        d_entry = Decimal(str(entry_price))
        d_current = Decimal(str(current_price))
        d_distance = Decimal(str(ticks)) * Decimal(str(tick_size))
    except (InvalidOperation, ValueError):
        return {"skip": True, "direction": direction, "reason": (
            f"틱 거리 계산 입력을 수로 변환하지 못함 (entry={entry_price!r}, current={current_price!r}, "
            f"tick_size={tick_size!r}, ticks={ticks!r})")}

    if kind == "stop":
        boundary = d_entry + d_distance if is_short else d_entry - d_distance
        triggered = d_current >= boundary if is_short else d_current <= boundary
    elif kind == "target":
        boundary = d_entry - d_distance if is_short else d_entry + d_distance
        triggered = d_current <= boundary if is_short else d_current >= boundary
    else:
        raise ValueError(f"evaluate_tick_exit: kind must be 'stop' or 'target', got {kind!r}")

    return {
        "skip": False,
        "triggered": bool(triggered),
        "direction": direction,
        "entry_price": float(d_entry),
        "current_price": float(d_current),
        "tick_size": float(Decimal(str(tick_size))),
        "tick_distance": float(ticks),
        "price_distance": float(d_distance),
        "exit_price": float(boundary),
    }
