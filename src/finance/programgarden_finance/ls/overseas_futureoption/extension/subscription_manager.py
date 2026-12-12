
from typing import Set, Callable, Any, Optional
import asyncio


class SubscriptionManager:
    
    def __init__(self):
        self._subscribed_symbols: Set[str] = set()
        self._lock = asyncio.Lock()
    
    async def subscribe(
        self,
        symbol: str,
        subscribe_fn: Callable[[str], Any]
    ) -> bool:
        async with self._lock:
            if symbol in self._subscribed_symbols:
                return False
            
            if asyncio.iscoroutinefunction(subscribe_fn):
                await subscribe_fn(symbol)
            else:
                subscribe_fn(symbol)
            
            self._subscribed_symbols.add(symbol)
            return True
    
    async def unsubscribe(
        self,
        symbol: str,
        unsubscribe_fn: Callable[[str], Any]
    ) -> bool:
        async with self._lock:
            if symbol not in self._subscribed_symbols:
                return False
            
            if asyncio.iscoroutinefunction(unsubscribe_fn):
                await unsubscribe_fn(symbol)
            else:
                unsubscribe_fn(symbol)
            
            self._subscribed_symbols.discard(symbol)
            return True
    
    async def sync_subscriptions(
        self,
        target_symbols: Set[str],
        subscribe_fn: Callable[[str], Any],
        unsubscribe_fn: Callable[[str], Any]
    ):
        async with self._lock:
            to_subscribe = target_symbols - self._subscribed_symbols
            to_unsubscribe = self._subscribed_symbols - target_symbols
            
            for symbol in to_unsubscribe:
                try:
                    if asyncio.iscoroutinefunction(unsubscribe_fn):
                        await unsubscribe_fn(symbol)
                    else:
                        unsubscribe_fn(symbol)
                except Exception:
                    pass
            
            for symbol in to_subscribe:
                try:
                    if asyncio.iscoroutinefunction(subscribe_fn):
                        await subscribe_fn(symbol)
                    else:
                        subscribe_fn(symbol)
                except Exception:
                    pass
            
            self._subscribed_symbols = target_symbols.copy()
    
    def is_subscribed(self, symbol: str) -> bool:
        return symbol in self._subscribed_symbols
    
    @property
    def subscribed_symbols(self) -> Set[str]:
        return self._subscribed_symbols.copy()
    
    @property
    def subscription_count(self) -> int:
        return len(self._subscribed_symbols)
    
    async def clear_all(self, unsubscribe_fn: Optional[Callable[[str], Any]] = None):
        async with self._lock:
            if unsubscribe_fn:
                for symbol in self._subscribed_symbols:
                    try:
                        if asyncio.iscoroutinefunction(unsubscribe_fn):
                            await unsubscribe_fn(symbol)
                        else:
                            unsubscribe_fn(symbol)
                    except Exception:
                        pass
            
            self._subscribed_symbols.clear()
