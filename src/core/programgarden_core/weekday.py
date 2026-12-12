
from __future__ import annotations

from typing import List

CANONICAL_WEEKDAYS: List[str] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

_ENGLISH_ALIASES = {
    "mon": "mon", "monday": "mon",
    "tue": "tue", "tues": "tue", "tuesday": "tue",
    "wed": "wed", "weds": "wed", "wednesday": "wed",
    "thu": "thu", "thur": "thu", "thurs": "thu", "thursday": "thu",
    "fri": "fri", "friday": "fri",
    "sat": "sat", "saturday": "sat",
    "sun": "sun", "sunday": "sun",
}

_KOREAN_ALIASES = {
    "월": "mon", "월요일": "mon",
    "화": "tue", "화요일": "tue",
    "수": "wed", "수요일": "wed",
    "목": "thu", "목요일": "thu",
    "금": "fri", "금요일": "fri",
    "토": "sat", "토요일": "sat",
    "일": "sun", "일요일": "sun",
}


class WeekdayValueError(ValueError):
    """"""


def _accepted_forms_message(value: object) -> str:
    return (
        f"Unknown weekday {value!r}. Use a canonical token "
        "(mon, tue, wed, thu, fri, sat, sun), a full English name "
        "(Monday..Sunday, any case), or a Korean form (월..일, 월요일..일요일)."
    )


def normalize_weekday(value: object) -> str:
    if not isinstance(value, str):
        raise WeekdayValueError(_accepted_forms_message(value))
    token = value.strip()
    if not token:
        raise WeekdayValueError(_accepted_forms_message(value))
    lowered = token.lower()
    if lowered in _ENGLISH_ALIASES:
        return _ENGLISH_ALIASES[lowered]
    if token in _KOREAN_ALIASES:
        return _KOREAN_ALIASES[token]
    raise WeekdayValueError(_accepted_forms_message(value))


def normalize_weekdays(values: object) -> List[str]:
    if isinstance(values, str):
        raise WeekdayValueError(
            "Weekday list must be a list of weekday names, not a single "
            f"string {values!r}."
        )
    if not isinstance(values, (list, tuple)):
        return values  # type: ignore[return-value]
    canonical: List[str] = []
    for item in values:
        token = normalize_weekday(item)
        if token not in canonical:
            canonical.append(token)
    return canonical
