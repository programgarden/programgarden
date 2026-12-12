
from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

PRODUCT_STOCK = "stock"
PRODUCT_FUTURES = "futures"
PRODUCT_KOREA = "korea"

UNIT_SECOND = "second"
UNIT_MINUTE = "minute"
UNIT_DAY = "day"
UNIT_WEEK = "week"
UNIT_MONTH = "month"
UNIT_YEAR = "year"

ALL_UNITS: Tuple[str, ...] = (
    UNIT_SECOND, UNIT_MINUTE, UNIT_DAY, UNIT_WEEK, UNIT_MONTH, UNIT_YEAR,
)

ALLOWED_UNITS: Dict[str, Tuple[str, ...]] = {
    PRODUCT_STOCK: (UNIT_MINUTE, UNIT_DAY, UNIT_WEEK, UNIT_MONTH, UNIT_YEAR),
    PRODUCT_FUTURES: (UNIT_SECOND, UNIT_MINUTE, UNIT_DAY, UNIT_WEEK, UNIT_MONTH),
    PRODUCT_KOREA: (UNIT_MINUTE, UNIT_DAY, UNIT_WEEK, UNIT_MONTH, UNIT_YEAR),
}

MINUTE_SIZE_MIN: Dict[str, int] = {PRODUCT_STOCK: 1, PRODUCT_FUTURES: 1, PRODUCT_KOREA: 1}
MINUTE_SIZE_MAX: Dict[str, int] = {PRODUCT_STOCK: 720, PRODUCT_FUTURES: 720, PRODUCT_KOREA: 120}
MINUTE_SIZE_MAX_PROVISIONAL: Dict[str, bool] = {
    PRODUCT_STOCK: False, PRODUCT_FUTURES: False, PRODUCT_KOREA: False,
}

SECOND_SIZES: Dict[str, Tuple[int, ...]] = {PRODUCT_FUTURES: (30,)}

_LEGACY_EXACT: Dict[str, Tuple[str, int]] = {
    "1d": (UNIT_DAY, 1), "1w": (UNIT_WEEK, 1), "1M": (UNIT_MONTH, 1), "1Y": (UNIT_YEAR, 1),
    "30s": (UNIT_SECOND, 30),
    "1m": (UNIT_MINUTE, 1), "5m": (UNIT_MINUTE, 5), "10m": (UNIT_MINUTE, 10),
    "15m": (UNIT_MINUTE, 15), "30m": (UNIT_MINUTE, 30), "60m": (UNIT_MINUTE, 60),
    "1min": (UNIT_MINUTE, 1), "5min": (UNIT_MINUTE, 5),
    "15min": (UNIT_MINUTE, 15), "30min": (UNIT_MINUTE, 30),
}
_LEGACY_MINUTE_RE = re.compile(r"^\s*(\d+)\s*(?:m|min)\s*$")
_LEGACY_SECOND_RE = re.compile(r"^\s*(\d+)\s*(?:s|sec)\s*$")

_SENTINEL = object()


class BarSpecError(ValueError):
    """"""


def parse_legacy_interval(interval) -> Optional[Tuple[str, int]]:
    if not isinstance(interval, str):
        return None
    token = interval.strip()
    if not token:
        return None
    if token in _LEGACY_EXACT:
        return _LEGACY_EXACT[token]
    m = _LEGACY_MINUTE_RE.match(token)
    if m:
        return (UNIT_MINUTE, int(m.group(1)))
    m = _LEGACY_SECOND_RE.match(token)
    if m:
        return (UNIT_SECOND, int(m.group(1)))
    if token in ALL_UNITS:
        return (token, 1)
    return None


def _coerce_size(value, default: int = 1) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise BarSpecError(f"BAR_SIZE_NOT_AN_INTEGER: bar_size must be a whole number, got {value!r}")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise BarSpecError(f"BAR_SIZE_NOT_AN_INTEGER: bar_size must be a whole number, got {value!r}")


def resolve(
    product: str,
    *,
    bar_unit=_SENTINEL,
    bar_size=_SENTINEL,
    interval=_SENTINEL,
) -> Tuple[str, int]:
    if product not in ALLOWED_UNITS:
        raise BarSpecError(
            f"UNKNOWN_HISTORY_PRODUCT: {product!r}; expected one of {sorted(ALLOWED_UNITS)}"
        )

    bu = None if bar_unit is _SENTINEL else bar_unit
    bs = None if bar_size is _SENTINEL else bar_size
    iv = None if interval is _SENTINEL else interval

    if isinstance(bu, str) and bu.strip():
        unit = bu.strip()
        size = _coerce_size(bs, default=1)
    else:
        parsed = parse_legacy_interval(iv)
        if parsed is not None:
            unit, size = parsed
        elif iv not in (None, ""):
            raise BarSpecError(_unsupported_message(product, f"interval={iv!r}"))
        else:
            unit, size = UNIT_DAY, 1

    return _validate(product, unit, size)


def _validate(product: str, unit: str, size: int) -> Tuple[str, int]:
    allowed = ALLOWED_UNITS[product]
    if unit not in allowed:
        raise BarSpecError(_unsupported_message(product, f"bar_unit={unit!r}"))
    if unit == UNIT_MINUTE:
        lo, hi = MINUTE_SIZE_MIN[product], MINUTE_SIZE_MAX[product]
        if not (lo <= size <= hi):
            raise BarSpecError(
                f"BAR_SIZE_OUT_OF_RANGE: {product} minute bars accept bar_size {lo}..{hi}; got {size}."
            )
        return (unit, size)
    if unit == UNIT_SECOND:
        sizes = SECOND_SIZES.get(product, ())
        if size not in sizes:
            raise BarSpecError(
                f"BAR_SIZE_OUT_OF_RANGE: {product} second bars accept bar_size in {list(sizes)}; got {size}."
            )
        return (unit, size)
    if size != 1:
        raise BarSpecError(
            f"BAR_SIZE_OUT_OF_RANGE: {unit} bars accept bar_size 1 only (one {unit} per bar); got {size}."
        )
    return (unit, size)


def _unsupported_message(product: str, got: str) -> str:
    units = ", ".join(ALLOWED_UNITS[product])
    extra = ""
    if UNIT_MINUTE in ALLOWED_UNITS[product]:
        extra += f" Minute bars accept bar_size {MINUTE_SIZE_MIN[product]}..{MINUTE_SIZE_MAX[product]}."
    if product in SECOND_SIZES:
        extra += f" Second bars accept bar_size in {list(SECOND_SIZES[product])}."
    return (
        f"UNSUPPORTED_HISTORY_BAR: {product} historical bars support units [{units}] "
        f"with bar_size 1 for day/week/month/year.{extra} Got {got}."
    )


def canonical_interval(unit: str, size: int) -> str:
    if unit == UNIT_MINUTE:
        return f"{size}m"
    if unit == UNIT_SECOND:
        return f"{size}s"
    return {UNIT_DAY: "1d", UNIT_WEEK: "1w", UNIT_MONTH: "1M", UNIT_YEAR: "1Y"}[unit]


def is_intraday(unit: str) -> bool:
    return unit in (UNIT_SECOND, UNIT_MINUTE)


STOCK_PERIOD_GUBUN: Dict[str, str] = {UNIT_DAY: "2", UNIT_WEEK: "3", UNIT_MONTH: "4", UNIT_YEAR: "5"}
KOREA_PERIOD_GUBUN: Dict[str, str] = {UNIT_DAY: "2", UNIT_WEEK: "3", UNIT_MONTH: "4", UNIT_YEAR: "5"}
FUTURES_PERIOD_GUBUN: Dict[str, str] = {UNIT_DAY: "0", UNIT_WEEK: "1", UNIT_MONTH: "2"}


def futures_minute_ncnt(unit: str, size: int) -> int:
    if unit == UNIT_SECOND:
        return 0
    return size


def unit_enum_values(product: str) -> list:
    return list(ALLOWED_UNITS[product])


def unit_enum_labels(product: str) -> Dict[str, str]:
    return {unit: f"i18n:enums.bar_unit.{unit}" for unit in ALLOWED_UNITS[product]}
