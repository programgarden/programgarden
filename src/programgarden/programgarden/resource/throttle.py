
from typing import Optional, Callable, Awaitable, Dict, Any
from datetime import datetime
import asyncio
import logging

from programgarden_core.models.resource import (
    ResourceUsage,
    ResourceLimits,
    ThrottleLevel,
    ThrottleState,
)
from programgarden.resource.monitor import ResourceMonitor
from programgarden.resource.limiter import ResourceLimiter

logger = logging.getLogger("programgarden.resource.throttle")


THROTTLE_CONFIG = {
    ThrottleLevel.NONE: {
        "delay_multiplier": 1.0,
        "concurrent_ratio": 1.0,
        "batch_size_ratio": 1.0,
        "pause_new": False,
    },
    ThrottleLevel.LIGHT: {
        "delay_multiplier": 1.1,
        "concurrent_ratio": 0.9,
        "batch_size_ratio": 0.9,
        "pause_new": False,
    },
    ThrottleLevel.MODERATE: {
        "delay_multiplier": 1.3,
        "concurrent_ratio": 0.7,
        "batch_size_ratio": 0.7,
        "pause_new": False,
    },
    ThrottleLevel.HEAVY: {
        "delay_multiplier": 1.5,
        "concurrent_ratio": 0.5,
        "batch_size_ratio": 0.5,
        "pause_new": False,
    },
    ThrottleLevel.CRITICAL: {
        "delay_multiplier": 1.7,
        "concurrent_ratio": 0.3,
        "batch_size_ratio": 0.3,
        "pause_new": True,
    },
}


THROTTLE_STRATEGIES = {
    "gradual": {
        ThrottleLevel.NONE: 0.0,
        ThrottleLevel.LIGHT: 0.60,
        ThrottleLevel.MODERATE: 0.75,
        ThrottleLevel.HEAVY: 0.90,
        ThrottleLevel.CRITICAL: 1.0,
    },
    "aggressive": {
        ThrottleLevel.NONE: 0.0,
        ThrottleLevel.LIGHT: 0.50,
        ThrottleLevel.MODERATE: 0.65,
        ThrottleLevel.HEAVY: 0.80,
        ThrottleLevel.CRITICAL: 0.95,
    },
    "conservative": {
        ThrottleLevel.NONE: 0.0,
        ThrottleLevel.LIGHT: 0.70,
        ThrottleLevel.MODERATE: 0.80,
        ThrottleLevel.HEAVY: 0.90,
        ThrottleLevel.CRITICAL: 1.0,
    },
}


class AdaptiveThrottle:
    
    def __init__(
        self,
        monitor: ResourceMonitor,
        limiter: ResourceLimiter,
        strategy: str = "gradual",
        adjust_interval_sec: float = 2.0,
    ):
        self._monitor = monitor
        self._limiter = limiter
        self._strategy = strategy
        self._adjust_interval = adjust_interval_sec
        
        self._state = ThrottleState(
            level=ThrottleLevel.NONE,
            max_concurrent_tasks=limiter.limits.max_workers,
            recommended_batch_size=10,
        )
        
        self._semaphore = asyncio.Semaphore(limiter.limits.max_workers)
        self._current_weight = 0.0
        self._weight_lock = asyncio.Lock()
        
        self._running = False
        self._task: Optional[asyncio.Task] = None
        
        self._on_level_change: Optional[Callable[[ThrottleState], Awaitable[None]]] = None
        self._on_critical: Optional[Callable[[ResourceUsage], Awaitable[None]]] = None
        
        self._thresholds = THROTTLE_STRATEGIES.get(strategy, THROTTLE_STRATEGIES["gradual"])
    
    async def start(self) -> None:
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._adjust_loop())
        logger.debug(f"AdaptiveThrottle started (strategy={self._strategy})")
    
    async def stop(self) -> None:
        self._running = False
        
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        
        logger.debug("AdaptiveThrottle stopped")
    
    async def _adjust_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._adjust_interval)
                
                if not self._running:
                    break
                
                usage = self._monitor.get_average_usage(seconds=5)
                new_level = self._calculate_level(usage)
                
                if new_level != self._state.level:
                    await self._change_level(new_level, usage)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Throttle adjust error: {e}")
    
    def _calculate_level(self, usage: ResourceUsage) -> ThrottleLevel:
        _, max_ratio = self._limiter.get_max_utilization(usage)
        
        for level in [
            ThrottleLevel.CRITICAL,
            ThrottleLevel.HEAVY,
            ThrottleLevel.MODERATE,
            ThrottleLevel.LIGHT,
        ]:
            if max_ratio >= self._thresholds[level]:
                return level
        
        return ThrottleLevel.NONE
    
    async def _change_level(self, new_level: ThrottleLevel, usage: ResourceUsage) -> None:
        old_level = self._state.level
        config = THROTTLE_CONFIG[new_level]
        limits = self._limiter.limits
        
        max_concurrent = max(1, int(limits.max_workers * config["concurrent_ratio"]))
        batch_size = max(1, int(10 * config["batch_size_ratio"]))
        
        self._state = ThrottleState(
            level=new_level,
            delay_multiplier=config["delay_multiplier"],
            max_concurrent_tasks=max_concurrent,
            recommended_batch_size=batch_size,
            paused_new_tasks=config["pause_new"],
            reason=f"Resource ratio: {self._limiter.get_max_utilization(usage)[1]:.1%}",
            since=datetime.utcnow(),
        )
        
        logger.info(f"Throttle level changed: {old_level.value} -> {new_level.value}")
        
        if self._on_level_change:
            try:
                await self._on_level_change(self._state)
            except Exception as e:
                logger.error(f"Level change callback error: {e}")
        
        if new_level == ThrottleLevel.CRITICAL and self._on_critical:
            try:
                await self._on_critical(usage)
            except Exception as e:
                logger.error(f"Critical callback error: {e}")
    
    def get_state(self) -> ThrottleState:
        return self._state
    
    async def acquire(
        self, 
        task_weight: float = 1.0,
        priority: int = 5,
        is_order: bool = False,
    ) -> bool:
        if self._state.paused_new_tasks and not is_order:
            if priority < 10:
                return False
        
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=0.001)
            acquired = True
        except asyncio.TimeoutError:
            acquired = False
        
        if acquired:
            async with self._weight_lock:
                self._current_weight += task_weight
            self._monitor.increment_workers()
        
        return acquired
    
    def release(self, task_weight: float = 1.0) -> None:
        self._semaphore.release()
        
        asyncio.create_task(self._decrease_weight(task_weight))
        self._monitor.decrement_workers()
    
    async def _decrease_weight(self, weight: float) -> None:
        async with self._weight_lock:
            self._current_weight = max(0, self._current_weight - weight)
    
    async def wait_until_available(
        self,
        task_weight: float = 1.0,
        timeout: Optional[float] = None,
        priority: int = 5,
        is_order: bool = False,
    ) -> bool:
        start = asyncio.get_event_loop().time()
        
        while True:
            if self._state.paused_new_tasks and not is_order and priority < 10:
                await asyncio.sleep(0.5)
                
                if timeout:
                    elapsed = asyncio.get_event_loop().time() - start
                    if elapsed >= timeout:
                        return False
                continue
            
            try:
                if timeout:
                    remaining = timeout - (asyncio.get_event_loop().time() - start)
                    if remaining <= 0:
                        return False
                    await asyncio.wait_for(self._semaphore.acquire(), timeout=remaining)
                else:
                    await self._semaphore.acquire()
                
                async with self._weight_lock:
                    self._current_weight += task_weight
                self._monitor.increment_workers()
                return True
                
            except asyncio.TimeoutError:
                return False
    
    def get_recommended_delay(self) -> float:
        base_delay = 0.1
        return base_delay * (self._state.delay_multiplier - 1.0)
    
    def get_recommended_batch_size(self, default: int = 10) -> int:
        config = THROTTLE_CONFIG[self._state.level]
        return max(1, int(default * config["batch_size_ratio"]))
    
    def get_effective_workers(self) -> int:
        return self._state.max_concurrent_tasks
    
    async def force_level(self, level: ThrottleLevel, reason: str = "Manual override") -> None:
        usage = self._monitor.get_usage()
        config = THROTTLE_CONFIG[level]
        limits = self._limiter.limits
        
        self._state = ThrottleState(
            level=level,
            delay_multiplier=config["delay_multiplier"],
            max_concurrent_tasks=max(1, int(limits.max_workers * config["concurrent_ratio"])),
            recommended_batch_size=max(1, int(10 * config["batch_size_ratio"])),
            paused_new_tasks=config["pause_new"],
            reason=reason,
            since=datetime.utcnow(),
        )
        
        logger.warning(f"Throttle level forced to {level.value}: {reason}")
    
    
    def on_level_change(
        self, 
        callback: Callable[[ThrottleState], Awaitable[None]]
    ) -> None:
        self._on_level_change = callback
    
    def on_critical(
        self, 
        callback: Callable[[ResourceUsage], Awaitable[None]]
    ) -> None:
        self._on_critical = callback
    
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def current_level(self) -> ThrottleLevel:
        return self._state.level
    
    @property
    def is_paused(self) -> bool:
        return self._state.paused_new_tasks
