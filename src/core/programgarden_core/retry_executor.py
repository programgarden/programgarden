
import asyncio
import random
import logging
from typing import Optional, Dict, Any, Callable, Awaitable, TYPE_CHECKING

from programgarden_core.models.resilience import (
    ResilienceConfig,
    RetryConfig,
    FallbackConfig,
    FallbackMode,
    RetryableError,
    RetryEvent,
)

if TYPE_CHECKING:
    from programgarden_core.bases.listener import ExecutionListener
    from programgarden_core.nodes.base import BaseMessagingNode

logger = logging.getLogger("programgarden.retry_executor")

DRY_RUN_MAX_RETRY_WAIT_SEC: float = 5.0


class RetryExecutor:

    def __init__(self):
        pass

    async def execute_with_retry(
        self,
        node: "BaseMessagingNode",
        execute_fn: Callable[[], Awaitable[Dict[str, Any]]],
        context: Any,
    ) -> Dict[str, Any]:
        config = node.resilience
        last_error: Optional[Exception] = None

        max_attempts = config.retry.max_retries + 1 if config.retry.enabled else 1

        for attempt in range(1, max_attempts + 1):
            try:
                return await execute_fn()

            except Exception as e:
                last_error = e
                error_type = node.is_retryable_error(e)

                if (
                    error_type is None
                    or not config.retry.enabled
                    or error_type not in config.retry.retry_on
                    or attempt >= max_attempts
                ):
                    logger.warning(
                        f"[{node.id}] 재시도 불가 또는 마지막 시도: {e} "
                        f"(error_type={error_type}, attempt={attempt}/{max_attempts})"
                    )
                    break

                retry_after = getattr(e, "retry_after", None)
                dry_run = bool(False)
                delay = self._calculate_delay(
                    config.retry, attempt, retry_after=retry_after, dry_run=dry_run
                )
                if delay is None:
                    logger.warning(
                        "[%s] Retry-After exceeds the retry wait budget; no further attempt",
                        node.id,
                    )
                    break

                logger.info(
                    f"[{node.id}] {error_type.value} 발생, "
                    f"재시도 {attempt}/{config.retry.max_retries}... {delay:.1f}초 후"
                    + (f" (Retry-After={retry_after:.0f}s)" if retry_after else "")
                )

                event = RetryEvent(
                    job_id=getattr(context, "job_id", "unknown"),
                    node_id=node.id,
                    attempt=attempt,
                    max_retries=config.retry.max_retries,
                    error_type=error_type,
                    error_message=str(e),
                    next_retry_in=delay,
                )
                if hasattr(context, "notify_retry"):
                    try:
                        await context.notify_retry(event)
                    except Exception as listener_error:
                        logger.warning(f"context.notify_retry failed: {listener_error}")

                await asyncio.sleep(delay)

        if hasattr(context, "send_notification"):
            try:
                from programgarden_core.bases.listener import (
                    NotificationCategory,
                    NotificationSeverity,
                )
                await context.send_notification(
                    category=NotificationCategory.RETRY_EXHAUSTED,
                    severity=NotificationSeverity.WARNING,
                    title=f"Retry exhausted: {node.id}",
                    message=f"{node.__class__.__name__} failed after {attempt} attempts: {last_error}",
                    node_id=node.id,
                    node_type=node.__class__.__name__,
                    data={
                        "node_id": node.id,
                        "node_type": node.__class__.__name__,
                        "max_retries": config.retry.max_retries,
                        "attempts": attempt,
                        "last_error": str(last_error),
                    },
                )
            except Exception as notify_err:
                logger.warning(f"RETRY_EXHAUSTED notification failed: {notify_err}")

        return self._handle_fallback(node, last_error, config.fallback)

    def _calculate_delay(
        self,
        config: RetryConfig,
        attempt: int,
        retry_after: Optional[float] = None,
        dry_run: bool = False,
    ) -> Optional[float]:
        if config.exponential_backoff:
            delay = config.base_delay * (2 ** (attempt - 1))
        else:
            delay = config.base_delay

        jitter = delay * 0.25 * (random.random() * 2 - 1)
        delay = delay + jitter

        limit = min(config.max_delay, DRY_RUN_MAX_RETRY_WAIT_SEC) if dry_run else config.max_delay
        if retry_after is not None and retry_after > limit:
            return None
        return max(min(delay, limit), retry_after or 0.0)

    def _handle_fallback(
        self,
        node: "BaseMessagingNode",
        error: Optional[Exception],
        config: FallbackConfig,
    ) -> Dict[str, Any]:
        if error is None:
            error = Exception("Unknown error")

        if config.mode == FallbackMode.ERROR:
            logger.error(f"[{node.id}] 모든 재시도 실패, 워크플로우 중단: {error}")
            raise error

        if config.mode == FallbackMode.SKIP:
            logger.warning(f"[{node.id}] 모든 재시도 실패, 노드 건너뛰기: {error}")
            return {
                "_skipped": True,
                "_error": str(error),
                "_error_type": type(error).__name__,
            }

        if config.mode == FallbackMode.DEFAULT_VALUE:
            if config.default_value is not None:
                logger.warning(
                    f"[{node.id}] 모든 재시도 실패, 기본값 반환: {error}"
                )
                return {
                    **config.default_value,
                    "_fallback": True,
                    "_error": str(error),
                }
            else:
                logger.error(
                    f"[{node.id}] fallback.mode=default_value이지만 default_value가 없습니다"
                )
                raise ValueError(
                    f"fallback.mode=default_value이지만 default_value가 없습니다: {node.id}"
                )

        raise error


__all__ = ["RetryExecutor"]
