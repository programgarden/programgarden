
from __future__ import annotations

import threading
import time
from typing import Dict, Optional

ORDER_PAUSE_SECONDS = 2.0

_lock = threading.Lock()
_pause_until: Dict[str, float] = {}


def _now() -> float:
    return time.monotonic()


def pause(appkey: Optional[str], seconds: float) -> None:
    if not appkey or seconds <= 0:
        return
    until = _now() + float(seconds)
    with _lock:
        if _pause_until.get(appkey, 0.0) < until:
            _pause_until[appkey] = until


def note_order(appkey: Optional[str]) -> None:
    pause(appkey, ORDER_PAUSE_SECONDS)


def paused_for(appkey: Optional[str]) -> float:
    if not appkey:
        return 0.0
    with _lock:
        until = _pause_until.get(appkey)
        if until is None:
            return 0.0
        left = until - _now()
        if left <= 0:
            _pause_until.pop(appkey, None)
            return 0.0
        return left


def reset() -> None:
    with _lock:
        _pause_until.clear()


__all__ = ["ORDER_PAUSE_SECONDS", "pause", "note_order", "paused_for", "reset"]
