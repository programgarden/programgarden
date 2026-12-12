
from __future__ import annotations

import threading
from typing import Any, ClassVar, Dict, Optional, Tuple, Type, TypeVar

T = TypeVar("T", bound="SingletonClientMixin")


class SingletonClientMixin:

    _singleton_instance: ClassVar[Optional[T]] = None
    _singleton_lock: ClassVar[threading.RLock] = threading.RLock()
    _singleton_args: ClassVar[Tuple[Any, ...]] = ()
    _singleton_kwargs: ClassVar[Dict[str, Any]] = {}

    @classmethod
    def get_instance(cls: Type[T], *args: Any, **kwargs: Any) -> T:
        with cls._singleton_lock:
            if cls._singleton_instance is None:
                cls._singleton_args = args
                cls._singleton_kwargs = kwargs
                cls._singleton_instance = cls(*args, **kwargs)  # type: ignore[call-arg]
            else:
                if args or kwargs:
                    if args != cls._singleton_args or kwargs != cls._singleton_kwargs:
                        raise ValueError(
                            "Singleton already initialized with different arguments. "
                            "Call reset_instance() before reconfiguring."
                        )
            return cls._singleton_instance  # type: ignore[return-value]

    @classmethod
    def reset_instance(cls) -> None:
        with cls._singleton_lock:
            cls._singleton_instance = None
            cls._singleton_args = ()
            cls._singleton_kwargs = {}
