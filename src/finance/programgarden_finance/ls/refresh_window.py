
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

OFF_WINDOW_REFRESH_S = 600.0
WINDOW_CHECK_S = 30.0


def window_open(window: Optional[Callable[[], bool]]) -> bool:
    if window is None:
        return True
    try:
        return bool(window())
    except Exception:
        return True


async def run_periodic_refresh(tracker: Any, *, sleep: Callable[[float], Any] = asyncio.sleep,
                               clock: Callable[[], float] = time.monotonic) -> None:
    window = getattr(tracker, "refresh_window", None)
    if window is None:
        while tracker._is_running:
            await sleep(tracker._refresh_interval)
            if tracker._is_running:
                await tracker._fetch_all_data()
        return
    last = clock()
    was_open = window_open(window)
    while tracker._is_running:
        interval = float(tracker._refresh_interval)
        await sleep(max(0.0, min(interval, WINDOW_CHECK_S)))
        if not tracker._is_running:
            return
        is_open = window_open(window)
        due = interval if is_open else max(interval, OFF_WINDOW_REFRESH_S)
        if (is_open and not was_open) or clock() - last >= due:
            await tracker._fetch_all_data()
            last = clock()
        was_open = is_open


__all__ = ["OFF_WINDOW_REFRESH_S", "WINDOW_CHECK_S", "run_periodic_refresh", "window_open"]
