from __future__ import annotations

import re
from typing import Any, Optional, Tuple

_CONTRACT = re.compile(r"^(?P<root>[A-Z0-9]{1,6}?)(?P<month>[FGHJKMNQUVXZ])(?P<year>\d{1,4})$")
_EXCHANGE = re.compile(r"^[A-Z]{2,8}$")


def canonical(text: Any) -> str:
    value = re.sub(r"\s+", "", str(text or "")).upper()
    if _CONTRACT.match(value):
        return value
    for sep in (":", "."):
        if value.count(sep) != 1:
            continue
        left, _, right = value.partition(sep)
        if _EXCHANGE.match(left) and _CONTRACT.match(right):
            return right
        if _CONTRACT.match(left) and _EXCHANGE.match(right):
            return left
        if sep == ":" and _EXCHANGE.match(left) and right:
            return right
    return value


def parse(text: Any) -> Optional[Tuple[str, str, str]]:
    match = _CONTRACT.match(canonical(text))
    if not match:
        return None
    year = match.group("year")
    if len(year) == 4:
        year = year[2:]
    elif len(year) == 3:
        return None
    return match.group("root"), match.group("month"), year


def same_contract(a: Any, b: Any) -> bool:
    ca, cb = canonical(a), canonical(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    pa, pb = parse(ca), parse(cb)
    if not pa or not pb or pa[0] != pb[0] or pa[1] != pb[1]:
        return False
    ya, yb = pa[2], pb[2]
    if len(ya) == len(yb):
        return ya == yb
    return ya[-1] == yb[-1]


def root_of(text: Any) -> str:
    parsed = parse(text)
    return parsed[0] if parsed else canonical(text)
