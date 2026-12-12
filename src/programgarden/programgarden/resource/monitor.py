
from typing import Optional, List, Deque
from collections import deque
from datetime import datetime, timedelta
import asyncio
import logging

from programgarden_core.models.resource import ResourceUsage

logger = logging.getLogger("programgarden.resource.monitor")


class ResourceMonitor:
    
    def __init__(
        self, 
        poll_interval_sec: float = 1.0,
        history_size: int = 300,
    ):
        self._poll_interval = poll_interval_sec
        self._history_size = history_size
        
        self._running = False
        self._task: Optional[asyncio.Task] = None
        
        self._current: Optional[ResourceUsage] = None
        self._history: Deque[ResourceUsage] = deque(maxlen=history_size)
        
        self._active_workers = 0
        self._pending_tasks = 0
        
        self._psutil_available = self._check_psutil()
    
    def _check_psutil(self) -> bool:
        try:
            import psutil
            return True
        except ImportError:
            logger.warning("psutil not available, using fallback monitoring")
            return False
    
    async def start(self) -> None:
        if self._running:
            return
        
        self._running = True
        
        self._current = await self._measure()
        self._history.append(self._current)
        
        self._task = asyncio.create_task(self._poll_loop())
        logger.debug(f"ResourceMonitor started (interval={self._poll_interval}s)")
    
    async def stop(self) -> None:
        self._running = False
        
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        
        logger.debug("ResourceMonitor stopped")
    
    async def _poll_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._poll_interval)
                
                if not self._running:
                    break
                
                usage = await self._measure()
                self._current = usage
                self._history.append(usage)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitor error: {e}")
                await asyncio.sleep(self._poll_interval)
    
    async def _measure(self) -> ResourceUsage:
        if self._psutil_available:
            return await self._measure_with_psutil()
        else:
            return self._measure_fallback()
    
    async def _measure_with_psutil(self) -> ResourceUsage:
        import psutil
        
        cpu_percent = psutil.cpu_percent(interval=None)
        
        if cpu_percent == 0.0 and len(self._history) == 0:
            cpu_percent = await asyncio.to_thread(
                psutil.cpu_percent, interval=0.1
            )
        
        mem = psutil.virtual_memory()
        memory_percent = mem.percent
        memory_used_mb = mem.used / (1024 * 1024)
        memory_available_mb = mem.available / (1024 * 1024)
        
        try:
            disk = psutil.disk_usage("/")
            disk_percent = disk.percent
            disk_used_gb = disk.used / (1024 * 1024 * 1024)
            disk_available_gb = disk.free / (1024 * 1024 * 1024)
        except Exception:
            disk_percent = 0.0
            disk_used_gb = 0.0
            disk_available_gb = 0.0
        
        return ResourceUsage(
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            memory_used_mb=memory_used_mb,
            memory_available_mb=memory_available_mb,
            disk_percent=disk_percent,
            disk_used_gb=disk_used_gb,
            disk_available_gb=disk_available_gb,
            active_workers=self._active_workers,
            pending_tasks=self._pending_tasks,
            timestamp=datetime.utcnow(),
        )
    
    def _measure_fallback(self) -> ResourceUsage:
        return ResourceUsage(
            cpu_percent=50.0,
            memory_percent=50.0,
            memory_used_mb=0.0,
            memory_available_mb=0.0,
            disk_percent=0.0,
            disk_used_gb=0.0,
            disk_available_gb=0.0,
            active_workers=self._active_workers,
            pending_tasks=self._pending_tasks,
            timestamp=datetime.utcnow(),
        )
    
    def get_usage(self) -> ResourceUsage:
        if self._current is None:
            if self._psutil_available:
                import psutil
                mem = psutil.virtual_memory()
                return ResourceUsage(
                    cpu_percent=psutil.cpu_percent(interval=0.1),
                    memory_percent=mem.percent,
                    memory_used_mb=mem.used / (1024 * 1024),
                    memory_available_mb=mem.available / (1024 * 1024),
                    active_workers=self._active_workers,
                    pending_tasks=self._pending_tasks,
                )
            else:
                return self._measure_fallback()
        
        return self._current
    
    async def get_usage_async(self) -> ResourceUsage:
        return await self._measure()
    
    def get_usage_history(self, seconds: int = 60) -> List[ResourceUsage]:
        if not self._history:
            return []
        
        cutoff = datetime.utcnow() - timedelta(seconds=seconds)
        return [u for u in self._history if u.timestamp >= cutoff]
    
    def get_average_usage(self, seconds: int = 10) -> ResourceUsage:
        history = self.get_usage_history(seconds)
        
        if not history:
            return self.get_usage()
        
        count = len(history)
        
        return ResourceUsage(
            cpu_percent=sum(u.cpu_percent for u in history) / count,
            memory_percent=sum(u.memory_percent for u in history) / count,
            memory_used_mb=sum(u.memory_used_mb for u in history) / count,
            memory_available_mb=sum(u.memory_available_mb for u in history) / count,
            disk_percent=sum(u.disk_percent for u in history) / count,
            disk_used_gb=sum(u.disk_used_gb for u in history) / count,
            disk_available_gb=sum(u.disk_available_gb for u in history) / count,
            active_workers=self._active_workers,
            pending_tasks=self._pending_tasks,
            timestamp=datetime.utcnow(),
        )
    
    def get_peak_usage(self, seconds: int = 60) -> ResourceUsage:
        history = self.get_usage_history(seconds)
        
        if not history:
            return self.get_usage()
        
        return ResourceUsage(
            cpu_percent=max(u.cpu_percent for u in history),
            memory_percent=max(u.memory_percent for u in history),
            memory_used_mb=max(u.memory_used_mb for u in history),
            memory_available_mb=min(u.memory_available_mb for u in history),
            disk_percent=max(u.disk_percent for u in history),
            disk_used_gb=max(u.disk_used_gb for u in history),
            disk_available_gb=min(u.disk_available_gb for u in history),
            active_workers=self._active_workers,
            pending_tasks=self._pending_tasks,
            timestamp=datetime.utcnow(),
        )
    
    
    def increment_workers(self, count: int = 1) -> None:
        self._active_workers += count
    
    def decrement_workers(self, count: int = 1) -> None:
        self._active_workers = max(0, self._active_workers - count)
    
    def increment_pending(self, count: int = 1) -> None:
        self._pending_tasks += count
    
    def decrement_pending(self, count: int = 1) -> None:
        self._pending_tasks = max(0, self._pending_tasks - count)
    
    def set_worker_counts(self, active: int, pending: int) -> None:
        self._active_workers = max(0, active)
        self._pending_tasks = max(0, pending)
    
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def history_count(self) -> int:
        return len(self._history)
