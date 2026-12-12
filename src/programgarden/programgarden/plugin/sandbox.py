
import asyncio
import logging
from typing import Any, Callable, Optional, List, TYPE_CHECKING
from datetime import datetime

if TYPE_CHECKING:
    from programgarden.resource import ResourceContext

logger = logging.getLogger(__name__)


class PluginError(Exception):
    pass


PLUGIN_TIMEOUT_CODE = "CONDITION_PLUGIN_TIMEOUT"


class PluginTimeoutError(PluginError):

    code = PLUGIN_TIMEOUT_CODE

    def __init__(self, plugin_id: str, timeout: float):
        self.plugin_id = plugin_id
        self.timeout = timeout
        super().__init__(f"Plugin '{plugin_id}' exceeded {timeout}s timeout ({PLUGIN_TIMEOUT_CODE})")


class PluginResourceError(PluginError):
    
    def __init__(self, plugin_id: str, reason: str):
        self.plugin_id = plugin_id
        self.reason = reason
        super().__init__(f"Plugin '{plugin_id}' resource limit: {reason}")


class PluginSandbox:
    
    def __init__(
        self,
        resource_context: Optional["ResourceContext"] = None,
        default_timeout: float = 30.0,
        default_batch_size: int = 100,
        track_memory: bool = False,
    ):
        self._resource_context = resource_context
        self._default_timeout = default_timeout
        self._default_batch_size = default_batch_size
        self._track_memory = track_memory
        
        self._stats = {
            "total_executions": 0,
            "timeouts": 0,
            "errors": 0,
            "total_time_sec": 0.0,
        }
    
    async def execute(
        self,
        plugin_id: str,
        plugin_callable: Callable,
        args: tuple = (),
        kwargs: Optional[dict] = None,
        timeout: Optional[float] = None,
        weight: float = 1.0,
        slow_detail: Optional[dict] = None,
    ) -> Any:
        kwargs = kwargs or {}
        timeout = timeout or self._default_timeout
        
        start_time = datetime.now()
        self._stats["total_executions"] += 1
        
        if self._resource_context:
            check = await self._resource_context.before_task(
                task_type=f"Plugin:{plugin_id}",
                weight=weight,
            )
            if not check["can_proceed"]:
                self._stats["errors"] += 1
                raise PluginResourceError(
                    plugin_id=plugin_id,
                    reason=check.get("reason", "Resource limit exceeded"),
                )
        
        try:
            if self._track_memory:
                result = await self._execute_with_memory_tracking(
                    plugin_callable, args, kwargs, timeout, plugin_id
                )
            else:
                result = await asyncio.wait_for(
                    self._call_plugin(plugin_callable, args, kwargs),
                    timeout=timeout,
                )
            
            elapsed = (datetime.now() - start_time).total_seconds()
            self._stats["total_time_sec"] += elapsed
            if timeout and elapsed > timeout:
                self._stats["slow"] = self._stats.get("slow", 0) + 1
                detail = " ".join(f"{k}={v}" for k, v in (slow_detail or {}).items())
                logger.warning(
                    f"PLUGIN_SLOW plugin={plugin_id} seconds={elapsed:.1f} limit_s={timeout}"
                    + (f" {detail}" if detail else "")
                )

            logger.debug(f"Plugin '{plugin_id}' completed in {elapsed:.2f}s")
            return result
            
        except asyncio.TimeoutError:
            self._stats["timeouts"] += 1
            logger.warning(f"Plugin '{plugin_id}' timed out after {timeout}s")
            raise PluginTimeoutError(plugin_id=plugin_id, timeout=timeout)

        except PluginTimeoutError:
            raise

        except Exception as e:
            self._stats["errors"] += 1
            logger.error(f"Plugin '{plugin_id}' error: {e}")
            raise
            
        finally:
            if self._resource_context:
                await self._resource_context.after_task(
                    task_type=f"Plugin:{plugin_id}",
                    weight=weight,
                )
    
    async def _call_plugin(
        self,
        plugin_callable: Callable,
        args: tuple,
        kwargs: dict,
    ) -> Any:
        if asyncio.iscoroutinefunction(plugin_callable):
            return await plugin_callable(*args, **kwargs)
        else:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None,
                lambda: plugin_callable(*args, **kwargs),
            )
    
    async def _execute_with_memory_tracking(
        self,
        plugin_callable: Callable,
        args: tuple,
        kwargs: dict,
        timeout: float,
        plugin_id: str,
    ) -> Any:
        try:
            import tracemalloc
            tracemalloc.start()
            start_memory = tracemalloc.get_traced_memory()[0]
        except ImportError:
            logger.warning("tracemalloc not available")
            return await asyncio.wait_for(
                self._call_plugin(plugin_callable, args, kwargs),
                timeout=timeout,
            )
        
        try:
            result = await asyncio.wait_for(
                self._call_plugin(plugin_callable, args, kwargs),
                timeout=timeout,
            )
            
            current, peak = tracemalloc.get_traced_memory()
            memory_used_mb = (peak - start_memory) / (1024 * 1024)
            
            if memory_used_mb > 50:
                logger.warning(
                    f"Plugin '{plugin_id}' used {memory_used_mb:.1f}MB memory"
                )
            else:
                logger.debug(
                    f"Plugin '{plugin_id}' memory: {memory_used_mb:.1f}MB"
                )
            
            return result
            
        finally:
            tracemalloc.stop()
    
    async def execute_batched(
        self,
        plugin_id: str,
        plugin_callable: Callable,
        symbols: List[Any],
        batch_size: Optional[int] = None,
        timeout_per_batch: Optional[float] = None,
        *,
        base_kwargs: Optional[dict] = None,
        slow_detail: Optional[dict] = None,
        **kwargs,
    ) -> dict:
        call_kwargs = {**(base_kwargs or {}), **kwargs}
        call_kwargs.pop("symbols", None)

        if batch_size is None:
            if self._resource_context:
                state = self._resource_context.get_throttle_state()
                batch_size = state.recommended_batch_size
            else:
                batch_size = self._default_batch_size
        batch_size = max(1, int(batch_size))

        timeout = timeout_per_batch or self._default_timeout

        if len(symbols) <= batch_size:
            return await self.execute(
                plugin_id=plugin_id,
                plugin_callable=plugin_callable,
                kwargs={**call_kwargs, "symbols": symbols},
                timeout=timeout,
                slow_detail=slow_detail,
            )

        data = call_kwargs.get("data")
        symbol_field = (call_kwargs.get("field_mapping") or {}).get("symbol_field", "symbol")

        def _code(sym: Any) -> str:
            return str(sym.get("symbol", "")) if isinstance(sym, dict) else str(sym)

        passed: List[Any] = []
        failed: List[Any] = []
        symbol_results: Any = []
        values: List[Any] = []
        total_batches = (len(symbols) + batch_size - 1) // batch_size

        for i in range(0, len(symbols), batch_size):
            batch = symbols[i:i + batch_size]
            batch_num = i // batch_size + 1
            logger.debug(
                f"Plugin '{plugin_id}' batch {batch_num}/{total_batches} "
                f"({len(batch)} symbols)"
            )
            batch_kwargs = {**call_kwargs, "symbols": batch}
            if isinstance(data, list):
                codes = {_code(sym) for sym in batch}
                batch_kwargs["data"] = [
                    row for row in data
                    if isinstance(row, dict) and str(row.get(symbol_field, "")) in codes
                ]

            result = await self.execute(
                plugin_id=f"{plugin_id}:batch{batch_num}",
                plugin_callable=plugin_callable,
                kwargs=batch_kwargs,
                timeout=timeout,
                slow_detail={**(slow_detail or {}), "batch": f"{batch_num}/{total_batches}",
                             "batch_symbols": len(batch)},
            )
            result = result if isinstance(result, dict) else {}
            passed.extend(result.get("passed_symbols") or [])
            failed.extend(result.get("failed_symbols") or [])
            rows = result.get("symbol_results")
            if isinstance(rows, dict):
                symbol_results = {**(symbol_results if isinstance(symbol_results, dict) else {}), **rows}
            elif isinstance(rows, list) and not isinstance(symbol_results, dict):
                symbol_results.extend(rows)
            values.extend(result.get("values") or [])

            if i + batch_size < len(symbols):
                await asyncio.sleep(0.01)

        return {
            "passed_symbols": passed,
            "failed_symbols": failed,
            "symbol_results": symbol_results,
            "values": values,
            "result": len(passed) > 0,
            "batched": True,
            "batch_count": total_batches,
        }

    def get_stats(self) -> dict:
        stats = self._stats.copy()
        
        if stats["total_executions"] > 0:
            stats["avg_time_sec"] = stats["total_time_sec"] / stats["total_executions"]
            stats["timeout_rate"] = stats["timeouts"] / stats["total_executions"]
            stats["error_rate"] = stats["errors"] / stats["total_executions"]
        
        return stats
    
    def reset_stats(self) -> None:
        self._stats = {
            "total_executions": 0,
            "timeouts": 0,
            "errors": 0,
            "total_time_sec": 0.0,
        }


_default_sandbox: Optional[PluginSandbox] = None


def get_sandbox(
    resource_context: Optional["ResourceContext"] = None,
) -> PluginSandbox:
    global _default_sandbox
    
    if resource_context is not None:
        return PluginSandbox(resource_context=resource_context)
    
    if _default_sandbox is None:
        _default_sandbox = PluginSandbox()
    
    return _default_sandbox


__all__ = [
    "PluginError",
    "PluginTimeoutError",
    "PluginResourceError",
    "PluginSandbox",
    "get_sandbox",
]
