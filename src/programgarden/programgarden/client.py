
from typing import Optional, List, Dict, Any, Awaitable, TypeVar
import asyncio
import concurrent.futures

from programgarden.resolver import WorkflowResolver, ValidationResult
from programgarden.executor import WorkflowExecutor
from programgarden_core.bases.listener import ExecutionListener
from programgarden_core.models.resource import ResourceLimits

_T = TypeVar("_T")


def _run_coro_sync(coro: Awaitable[_T]) -> _T:
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro)).result()


class ProgramGarden:

    def __init__(self):
        self.resolver = WorkflowResolver()
        self.executor = WorkflowExecutor()

    def validate(self, definition: Dict[str, Any]) -> ValidationResult:
        return self.resolver.validate(definition)

    def validate_deep(self, *args, **kwargs) -> ValidationResult:
        raise NotImplementedError("Deep validation runs on the ProgramGarden platform only.")

    def run(
        self,
        definition: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        secrets: Optional[Dict[str, Any]] = None,
        resource_limits: Optional[Dict[str, Any]] = None,
        storage_dir: Optional[str] = None,
        wait: bool = True,
        timeout: Optional[float] = None,
        execution_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        from programgarden.run_options import refuse_unsupported
        refuse_unsupported(context)
        limits = None
        if resource_limits:
            limits = ResourceLimits(**resource_limits)

        async def _run():
            job = await self.executor.execute(
                definition,
                context_params=context,
                secrets=secrets,
                resource_limits=limits,
                storage_dir=storage_dir,
                execution_key=execution_key,
            )

            if wait:
                loop = asyncio.get_running_loop()
                start_time = loop.time() if timeout else None
                while job.status in ("pending", "running"):
                    await asyncio.sleep(0.1)
                    if timeout and loop.time() - start_time > timeout:
                        break

            return job.get_state()

        return _run_coro_sync(_run())

    async def run_async(
        self,
        definition: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        secrets: Optional[Dict[str, Any]] = None,
        resource_limits: Optional[Dict[str, Any]] = None,
        storage_dir: Optional[str] = None,
        listeners: Optional[List[ExecutionListener]] = None,
        execution_key: Optional[str] = None,
    ):
        from programgarden.run_options import refuse_unsupported
        refuse_unsupported(context)
        limits = None
        if resource_limits:
            limits = ResourceLimits(**resource_limits)

        return await self.executor.execute(
            definition,
            context_params=context,
            secrets=secrets,
            resource_limits=limits,
            storage_dir=storage_dir,
            execution_key=execution_key,
            listeners=listeners,
        )

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        job = self.executor.get_job(job_id)
        return job.get_state() if job else None

    def list_jobs(self) -> List[Dict[str, Any]]:
        return [job.get_state() for job in self.executor.list_jobs()]

    @staticmethod
    def list_node_types(category: Optional[str] = None) -> List[Dict[str, Any]]:
        from programgarden.tools import list_node_types
        return list_node_types(category)

    @staticmethod
    def list_plugins(
        category: Optional[str] = None,
        product: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        from programgarden.tools import list_plugins
        return list_plugins(category, product)

    @staticmethod
    def list_categories() -> List[Dict[str, Any]]:
        from programgarden.tools import list_categories
        return list_categories()
