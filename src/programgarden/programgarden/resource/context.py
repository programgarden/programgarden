
from typing import Optional, Dict, Any, Callable, Awaitable
from datetime import datetime
import asyncio
import logging

from programgarden_core.models.resource import (
    ResourceUsage,
    ResourceLimits,
    ThrottleLevel,
    ThrottleState,
    ResourceHints,
    get_node_hints,
)
from programgarden.resource.monitor import ResourceMonitor
from programgarden.resource.limiter import ResourceLimiter
from programgarden.resource.throttle import AdaptiveThrottle

logger = logging.getLogger("programgarden.resource.context")


class ResourceContext:
    
    def __init__(
        self,
        monitor: ResourceMonitor,
        limiter: ResourceLimiter,
        throttle: AdaptiveThrottle,
    ):
        self._monitor = monitor
        self._limiter = limiter
        self._throttle = throttle
        self._started = False
    
    @classmethod
    async def create(
        cls,
        limits: Optional[ResourceLimits] = None,
        auto_detect: bool = True,
        poll_interval_sec: float = 1.0,
        throttle_strategy: str = "gradual",
    ) -> "ResourceContext":
        if limits:
            limiter = ResourceLimiter(limits)
            strategy = limits.throttle_strategy
        elif auto_detect:
            limiter = ResourceLimiter.from_auto_detect()
            strategy = throttle_strategy
        else:
            limiter = ResourceLimiter(ResourceLimits())
            strategy = throttle_strategy
        
        monitor = ResourceMonitor(poll_interval_sec=poll_interval_sec)
        
        throttle = AdaptiveThrottle(
            monitor=monitor,
            limiter=limiter,
            strategy=strategy,
        )
        
        ctx = cls(monitor, limiter, throttle)
        return ctx
    
    async def start(self) -> None:
        if self._started:
            return
        
        await self._monitor.start()
        await self._throttle.start()
        self._started = True
        logger.debug("ResourceContext started")
    
    async def stop(self) -> None:
        if not self._started:
            return
        
        await self._throttle.stop()
        await self._monitor.stop()
        self._started = False
        logger.debug("ResourceContext stopped")
    
    async def __aenter__(self) -> "ResourceContext":
        await self.start()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()
    
    
    def get_usage(self) -> ResourceUsage:
        return self._monitor.get_usage()
    
    async def get_usage_async(self) -> ResourceUsage:
        return await self._monitor.get_usage_async()
    
    def get_limits(self) -> ResourceLimits:
        return self._limiter.limits
    
    def get_throttle_state(self) -> ThrottleState:
        return self._throttle.get_state()
    
    def is_healthy(self) -> bool:
        usage = self._monitor.get_usage()
        return self._limiter.is_within_limits(usage)
    
    def get_health_summary(self) -> Dict[str, Any]:
        usage = self._monitor.get_usage()
        throttle = self._throttle.get_state()
        
        return {
            "healthy": self._limiter.is_within_limits(usage),
            "usage": usage.to_summary(),
            "throttle": throttle.to_summary(),
            "violation": self._limiter.get_violation(usage),
        }
    
    
    async def before_task(
        self,
        task_type: str,
        weight: float = 1.0,
        is_order: bool = False,
        priority: int = 5,
        timeout: Optional[float] = 30.0,
    ) -> Dict[str, Any]:
        start_time = asyncio.get_event_loop().time()
        
        hints = get_node_hints(task_type)
        effective_weight = weight * hints.weight
        effective_priority = priority if priority != 5 else hints.priority
        
        ORDER_NODE_TYPES = {
            "OverseasStockNewOrderNode", "OverseasStockModifyOrderNode", "OverseasStockCancelOrderNode",
            "OverseasFuturesNewOrderNode", "OverseasFuturesModifyOrderNode", "OverseasFuturesCancelOrderNode",
        }
        if task_type in ORDER_NODE_TYPES:
            is_order = True
            effective_priority = 10
        
        acquired = await self._throttle.wait_until_available(
            task_weight=effective_weight,
            timeout=timeout,
            priority=effective_priority,
            is_order=is_order,
        )
        
        waited = asyncio.get_event_loop().time() - start_time
        state = self._throttle.get_state()
        
        if acquired:
            return {
                "can_proceed": True,
                "waited": waited,
                "recommended_delay": self._throttle.get_recommended_delay(),
                "recommended_batch_size": self._throttle.get_recommended_batch_size(),
                "throttle_level": state.level.value,
                "reason": None,
            }
        else:
            return {
                "can_proceed": False,
                "waited": waited,
                "recommended_delay": 0,
                "recommended_batch_size": 1,
                "throttle_level": state.level.value,
                "reason": state.reason or "Resource limit or timeout",
            }
    
    async def after_task(
        self,
        task_type: str,
        weight: float = 1.0,
    ) -> None:
        hints = get_node_hints(task_type)
        effective_weight = weight * hints.weight
        self._throttle.release(task_weight=effective_weight)
    
    async def check_can_proceed(
        self,
        task_type: str = "default",
        weight: float = 1.0,
    ) -> bool:
        state = self._throttle.get_state()
        
        if state.paused_new_tasks:
            hints = get_node_hints(task_type)
            if hints.priority < 10:
                return False
        
        usage = self._monitor.get_usage()
        headroom = self._limiter.get_headroom(usage)
        
        if headroom["cpu"] < 10 or headroom["memory"] < 10:
            return False
        
        return True
    
    
    def get_expression_context(self) -> Dict[str, Any]:
        state = self._throttle.get_state()
        usage = self._monitor.get_usage()
        limits = self._limiter.limits
        
        return {
            "recommended_batch_size": state.recommended_batch_size,
            "max_symbols": limits.max_symbols_per_condition,
            "max_backtest_days": limits.max_backtest_days,
            "max_workers": state.max_concurrent_tasks,
            "throttle_level": state.level.value,
            "cpu_percent": usage.cpu_percent,
            "memory_percent": usage.memory_percent,
            "is_healthy": self.is_healthy(),
        }
    
    
    def on_throttle_change(
        self,
        callback: Callable[[ThrottleState], Awaitable[None]]
    ) -> None:
        self._throttle.on_level_change(callback)
    
    def on_critical(
        self,
        callback: Callable[[ResourceUsage], Awaitable[None]]
    ) -> None:
        self._throttle.on_critical(callback)
    
    
    @property
    def monitor(self) -> ResourceMonitor:
        return self._monitor
    
    @property
    def limiter(self) -> ResourceLimiter:
        return self._limiter
    
    @property
    def throttle(self) -> AdaptiveThrottle:
        return self._throttle
    
    @property
    def is_started(self) -> bool:
        return self._started
