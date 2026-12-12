
from typing import Optional, List, Dict, Any
from pathlib import Path
import asyncio

_executor = None


def _resolve_data_dir(storage_dir: Optional[str] = None) -> Path:
    if storage_dir:
        p = Path(storage_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    default = Path("/app/data")
    try:
        default.mkdir(parents=True, exist_ok=True)
        return default
    except (PermissionError, OSError):
        fallback = Path("./app/data")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _get_executor():
    global _executor
    if _executor is None:
        from programgarden.executor import WorkflowExecutor
        _executor = WorkflowExecutor()
    return _executor


def start_job(
    workflow_id: str,
    context: Dict[str, Any],
) -> Dict[str, Any]:
    from programgarden.run_options import refuse_unsupported
    refuse_unsupported(context)
    from programgarden.tools.definition_tools import get_workflow

    definition = get_workflow(workflow_id)
    if not definition:
        raise ValueError(f"Workflow not found: {workflow_id}")

    executor = _get_executor()

    async def _start():
        job = await executor.execute(definition, context)
        return job.get_state()

    return asyncio.run(_start())


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    executor = _get_executor()
    job = executor.get_job(job_id)
    return job.get_state() if job else None


def list_jobs(
    workflow_id: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    executor = _get_executor()
    jobs = executor.list_jobs()

    result = []
    for job in jobs:
        state = job.get_state()

        if workflow_id and state.get("workflow_id") != workflow_id:
            continue
        if status and state.get("status") != status:
            continue

        result.append(state)

    return result


def pause_job(job_id: str, save_state: bool = True) -> Dict[str, Any]:
    executor = _get_executor()
    job = executor.get_job(job_id)

    if not job:
        raise ValueError(f"Job not found: {job_id}")

    async def _pause():
        await job.pause()
        return job.get_state()

    return asyncio.run(_pause())


def resume_job(job_id: str, restore_state: bool = True) -> Dict[str, Any]:
    executor = _get_executor()
    job = executor.get_job(job_id)

    if not job:
        raise ValueError(f"Job not found: {job_id}")

    async def _resume():
        await job.resume()
        return job.get_state()

    return asyncio.run(_resume())


def cancel_job(job_id: str) -> Dict[str, Any]:
    executor = _get_executor()
    job = executor.get_job(job_id)

    if not job:
        raise ValueError(f"Job not found: {job_id}")

    async def _cancel():
        await job.cancel()
        return job.get_state()

    return asyncio.run(_cancel())


def get_job_state(job_id: str) -> Optional[Dict[str, Any]]:
    job = get_job(job_id)
    if not job:
        return None

    return {
        "job_id": job_id,
        "paused_at": job.get("paused_at"),
        "positions": [],
        "balances": {},
        "pending_orders": [],
        "condition_states": {},
        "can_restore": True,
    }


def emergency_close_all(job_id: str) -> Dict[str, Any]:
    return {
        "job_id": job_id,
        "closed_positions": [],
        "cancelled_orders": [],
        "status": "not_implemented",
        "error": "Emergency liquidation is not implemented; no position or order was changed.",
    }


async def cancel_all_orders_async(job_id: str, *, executor=None) -> Dict[str, Any]:
    owner = executor if executor is not None else _get_executor()
    job = owner.get_job(job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    task = job._task
    if task is None or task.get_loop() is not asyncio.get_running_loop():
        raise RuntimeError("Pending cancellation requires the owning job event loop")
    return await job.cancel_pending_orders()


def cancel_all_orders(job_id: str, *, executor=None) -> Dict[str, Any]:
    owner = executor if executor is not None else _get_executor()
    job = owner.get_job(job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        task = job._task
        if task is None or not task.get_loop().is_running():
            raise RuntimeError("Pending cancellation requires the active job event loop") from None
        future = asyncio.run_coroutine_threadsafe(job.cancel_pending_orders(), task.get_loop())
        try:
            return future.result(timeout=125)
        except TimeoutError:
            future.cancel()
            raise
    raise RuntimeError("Use await cancel_all_orders_async(job_id, executor=pg.executor) on the owning loop")


def restore_job(
    definition: Dict[str, Any],
    job_id: str,
    secrets: Optional[Dict[str, Any]] = None,
    listeners: Optional[List] = None,
    storage_dir: Optional[str] = None,
    execution_key: Optional[str] = None,
) -> Dict[str, Any]:
    executor = _get_executor()

    async def _restore():
        job = await executor.restore(
            definition=definition,
            job_id=job_id,
            secrets=secrets,
            listeners=listeners,
            storage_dir=storage_dir,
            execution_key=execution_key,
        )
        return job.get_state()

    return asyncio.run(_restore())


def has_checkpoint(
    workflow_id: str,
    job_id: str,
    storage_dir: Optional[str] = None,
    execution_key: Optional[str] = None,
) -> bool:
    from programgarden.database.checkpoint_manager import CheckpointManager

    db_dir = _resolve_data_dir(storage_dir)
    from programgarden.database.db_naming import engine_db_filename
    db_path = db_dir / engine_db_filename(workflow_id=workflow_id, job_id=job_id, execution_key=execution_key)
    if not db_path.exists():
        return False

    mgr = CheckpointManager(str(db_path))
    return mgr.has_checkpoint(job_id)


def get_checkpoint_info(
    workflow_id: str,
    job_id: str,
    storage_dir: Optional[str] = None,
    execution_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    from programgarden.database.checkpoint_manager import CheckpointManager

    db_dir = _resolve_data_dir(storage_dir)
    from programgarden.database.db_naming import engine_db_filename
    db_path = db_dir / engine_db_filename(workflow_id=workflow_id, job_id=job_id, execution_key=execution_key)
    if not db_path.exists():
        return None

    mgr = CheckpointManager(str(db_path))
    return mgr.get_checkpoint_info(job_id)
