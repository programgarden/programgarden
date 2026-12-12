
from __future__ import annotations

import functools
import time
from typing import Any, Awaitable, Callable, TypeVar

T = TypeVar("T")


def marks_refresh(attr: str, error_key: str) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    def decorate(fn: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @functools.wraps(fn)
        async def wrapper(self: Any, *args: Any, **kwargs: Any) -> T:
            started = time.monotonic()
            result = await fn(self, *args, **kwargs)
            errors = getattr(self, "_last_errors", None)
            if not (isinstance(errors, dict) and error_key in errors):
                setattr(self, attr, started)
            return result
        return wrapper
    return decorate


POSITIONS_CHECKED_SINCE = "positions_checked_since"
OPEN_ORDERS_CHECKED_SINCE = "open_orders_checked_since"

__all__ = ["marks_refresh", "POSITIONS_CHECKED_SINCE", "OPEN_ORDERS_CHECKED_SINCE"]
