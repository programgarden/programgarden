from programgarden_core.exceptions import TokenNotFoundException
from dataclasses import dataclass, field
import asyncio
import inspect
import threading
import time
from typing import Awaitable, Callable, Optional, Tuple

from .config import URLS
from .token_errors import TokenReissueLimitExceeded
import logging

logger = logging.getLogger("programgarden.ls.token_manager")

TOKEN_REFRESH_SKEW_SECONDS = 300

FORCED_REISSUE_MAX = 3
FORCED_REISSUE_WINDOW_SECONDS = 600
FORCED_REISSUE_MIN_INTERVAL_SECONDS = 2.0


def provider_accepts_kwarg(fn: Callable, name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


@dataclass
class TokenManager:
    appkey: Optional[str] = None
    appsecretkey: Optional[str] = None
    access_token: Optional[str] = None
    token_type: Optional[str] = None
    scope: Optional[str] = None
    expires_in: Optional[int] = None
    acquired_at: Optional[float] = None
    paper_trading: bool = False
    wss_url: Optional[str] = None
    token_provider: Optional[Callable[..., Tuple[str, float]]] = field(
        default=None, compare=False, repr=False
    )
    async_token_provider: Optional[Callable[..., Awaitable[Tuple[str, float]]]] = field(
        default=None, compare=False, repr=False
    )

    def __post_init__(self):
        self._refresh_lock = threading.Lock()
        self._async_refresh_lock: Optional[asyncio.Lock] = None
        self._token_generation: int = 0
        self._forced_reissue_times: list[float] = []
        self._on_token_refreshed: Optional[Callable[[str, float], None]] = None

    @property
    def expires_at(self) -> Optional[float]:
        if self.acquired_at is None or self.expires_in is None:
            return None
        return self.acquired_at + self.expires_in

    @property
    def token_generation(self) -> int:
        return self._token_generation

    def is_expired(self, skew_seconds: int = TOKEN_REFRESH_SKEW_SECONDS) -> bool:
        if self.expires_at is None:
            return True
        return time.time() >= (self.expires_at - skew_seconds)

    def is_token_available(self) -> bool:
        return self.access_token is not None and not self.is_expired()

    def set_on_token_refreshed(
        self, callback: Optional[Callable[[str, float], None]]
    ) -> None:
        self._on_token_refreshed = callback

    def ensure_fresh_token(self, force_refresh: bool = False) -> bool:
        if not force_refresh and not self.is_expired():
            return True
        return self._refresh_token(force=force_refresh)

    async def ensure_fresh_token_async(self, force_refresh: bool = False) -> bool:
        if not force_refresh and not self.is_expired():
            return True
        return await self._async_refresh_token(force=force_refresh)

    def get_bearer_token(self) -> str:
        if self.is_expired():
            self._refresh_token()

        if not self.access_token:
            raise TokenNotFoundException()
        return f"Bearer {self.access_token}"

    def configure_trading_mode(self, paper_trading: bool) -> None:
        mode = bool(paper_trading)
        self.paper_trading = mode
        self.wss_url = URLS.get_wss_url(mode)

    def has_provider(self) -> bool:
        return self.token_provider is not None or self.async_token_provider is not None

    def apply_token(self, access_token: str, expires_at: float) -> None:
        self.access_token = access_token
        self.token_type = self.token_type or "Bearer"
        now = time.time()
        self.acquired_at = now
        self.expires_in = max(0, int(expires_at - now))
        self._token_generation += 1
        self._notify_refreshed(access_token, expires_at)

    def update_from_block(self, block) -> None:
        if not block:
            return
        self.access_token = block.access_token
        self.token_type = getattr(block, "token_type", None)
        self.scope = getattr(block, "scope", None)
        self.expires_in = getattr(block, "expires_in", None)
        self.acquired_at = time.time()
        self._token_generation += 1
        if self.expires_in is not None:
            self._notify_refreshed(self.access_token, self.acquired_at + self.expires_in)

    def _notify_refreshed(self, access_token: str, expires_at: float) -> None:
        callback = self._on_token_refreshed
        if callback is None or not access_token:
            return
        try:
            callback(access_token, expires_at)
        except Exception as exc:
            logger.warning(f"on_token_refreshed callback failed: {exc}")

    def force_reissue(self, observed_generation: Optional[int] = None) -> bool:
        return self._refresh_token(force=True, observed_generation=observed_generation)

    async def force_reissue_async(self, observed_generation: Optional[int] = None) -> bool:
        return await self._async_refresh_token(
            force=True, observed_generation=observed_generation
        )

    def _joined_other_reissue(self, observed_generation: Optional[int]) -> bool:
        if observed_generation is None:
            return False
        return self._token_generation != observed_generation and self.is_token_available()

    _REISSUE_LIMIT_MESSAGE = (
        f"LS 토큰을 {FORCED_REISSUE_WINDOW_SECONDS}초 안에 {FORCED_REISSUE_MAX}회 새로 "
        "발급했는데도 계속 거부됩니다. 재발급으로 풀리는 문제가 아니므로 멈춥니다 — "
        "앱키 권한(해당 시세/주문 TR 사용 가능 여부)과 같은 앱키를 쓰는 다른 프로그램을 "
        "확인하세요."
    )

    def _reissue_budget_left(self) -> int:
        now = time.time()
        self._forced_reissue_times = [
            t for t in self._forced_reissue_times if now - t < FORCED_REISSUE_WINDOW_SECONDS
        ]
        return FORCED_REISSUE_MAX - len(self._forced_reissue_times)

    def _reissue_gap_remaining(self) -> float:
        if not self._forced_reissue_times:
            return 0.0
        gap = time.time() - self._forced_reissue_times[-1]
        return max(0.0, FORCED_REISSUE_MIN_INTERVAL_SECONDS - gap)

    def _check_forced_reissue_budget(self) -> None:
        if self._reissue_budget_left() <= 0:
            raise TokenReissueLimitExceeded(self._REISSUE_LIMIT_MESSAGE)
        wait = self._reissue_gap_remaining()
        if wait > 0:
            time.sleep(wait)

    async def _check_forced_reissue_budget_async(self) -> None:
        if self._reissue_budget_left() <= 0:
            raise TokenReissueLimitExceeded(self._REISSUE_LIMIT_MESSAGE)
        wait = self._reissue_gap_remaining()
        if wait > 0:
            await asyncio.sleep(wait)

    def _sync_lock_async(self):
        lock = self._refresh_lock

        class _Guard:
            async def __aenter__(self_):
                acquired = await asyncio.to_thread(lock.acquire, True, 10)
                if not acquired:
                    raise TimeoutError(
                        "token refresh lock timeout (another refresh is in progress)"
                    )
                return self_

            async def __aexit__(self_, *exc):
                lock.release()
                return False

        return _Guard()

    def _record_forced_reissue(self) -> None:
        self._forced_reissue_times.append(time.time())

    def _provider_kwargs(self, fn: Callable, force: bool) -> dict:
        if not force:
            return {}
        kwargs = {}
        if provider_accepts_kwarg(fn, "force_reissue"):
            kwargs["force_reissue"] = True
        if provider_accepts_kwarg(fn, "stale_token"):
            kwargs["stale_token"] = self.access_token
        if "force_reissue" not in kwargs:
            logger.warning(
                "token_provider 가 force_reissue 를 받지 않습니다 — 서버가 캐시된(죽었을 수 있는) "
                "토큰을 그대로 돌려줄 수 있습니다. provider 를 최신 시그니처로 올리세요."
            )
        return kwargs

    def _refresh_token(
        self, force: bool = False, observed_generation: Optional[int] = None
    ) -> bool:
        if self.token_provider is not None:
            if not self._refresh_lock.acquire(timeout=10):
                logger.warning("Token refresh lock timeout - another refresh in progress")
                return self.is_token_available()
            try:
                if self._joined_other_reissue(observed_generation):
                    logger.info("Joined another caller's token reissue (sync, provider)")
                    return True
                if not force and not self.is_expired():
                    return True
                if force:
                    self._check_forced_reissue_budget()
                kwargs = self._provider_kwargs(self.token_provider, force)
                access_token, expires_at = self.token_provider(**kwargs)
                if access_token:
                    self.apply_token(access_token, expires_at)
                    if force:
                        self._record_forced_reissue()
                    logger.info(
                        "Token refreshed via token_provider (sync, force=%s)", force
                    )
                    return True
                logger.error("token_provider returned an empty access_token (sync)")
                return False
            except TokenReissueLimitExceeded:
                raise
            except Exception as e:
                logger.error(f"token_provider refresh failed (sync): {e}")
                return False
            finally:
                self._refresh_lock.release()

        if not self.appkey or not self.appsecretkey:
            return False

        if not self._refresh_lock.acquire(timeout=10):
            logger.warning("Token refresh lock timeout - another refresh in progress")
            return self.is_token_available()

        try:
            if self._joined_other_reissue(observed_generation):
                logger.info("Joined another caller's token reissue (sync, self-issue)")
                return True
            if not force and not self.is_expired():
                return True
            if force:
                self._check_forced_reissue_budget()

            from .oauth.generate_token import GenerateToken
            from .oauth.generate_token.token.blocks import TokenInBlock

            last_error = None
            for attempt in range(2):
                try:
                    response = GenerateToken().token(
                        TokenInBlock(
                            appkey=self.appkey,
                            appsecretkey=self.appsecretkey,
                        )
                    ).req()

                    if response.block and response.block.access_token:
                        self.update_from_block(response.block)
                        if force:
                            self._record_forced_reissue()
                        logger.info("Token refreshed successfully (sync, force=%s)", force)
                        return True
                except Exception as e:
                    last_error = e
                    if attempt < 1:
                        time.sleep(1)

            logger.error(f"Token refresh failed after 2 attempts: {last_error}")
            return False
        finally:
            self._refresh_lock.release()

    async def _async_refresh_token(
        self, force: bool = False, observed_generation: Optional[int] = None
    ) -> bool:
        if self.has_provider():
            if self._async_refresh_lock is None:
                self._async_refresh_lock = asyncio.Lock()
            async with self._async_refresh_lock, self._sync_lock_async():
                if self._joined_other_reissue(observed_generation):
                    logger.info("Joined another caller's token reissue (async, provider)")
                    return True
                if not force and not self.is_expired():
                    return True
                try:
                    if force:
                        await self._check_forced_reissue_budget_async()
                    if self.async_token_provider is not None:
                        fn = self.async_token_provider
                        access_token, expires_at = await fn(
                            **self._provider_kwargs(fn, force)
                        )
                    else:
                        fn = self.token_provider
                        access_token, expires_at = fn(**self._provider_kwargs(fn, force))
                    if access_token:
                        self.apply_token(access_token, expires_at)
                        if force:
                            self._record_forced_reissue()
                        logger.info(
                            "Token refreshed via token_provider (async, force=%s)", force
                        )
                        return True
                    logger.error("token_provider returned an empty access_token (async)")
                    return False
                except TokenReissueLimitExceeded:
                    raise
                except Exception as e:
                    logger.error(f"token_provider refresh failed (async): {e}")
                    return False

        if not self.appkey or not self.appsecretkey:
            return False

        if self._async_refresh_lock is None:
            self._async_refresh_lock = asyncio.Lock()

        async with self._async_refresh_lock, self._sync_lock_async():
            if self._joined_other_reissue(observed_generation):
                logger.info("Joined another caller's token reissue (async, self-issue)")
                return True
            if not force and not self.is_expired():
                return True
            if force:
                await self._check_forced_reissue_budget_async()

            from .oauth.generate_token import GenerateToken
            from .oauth.generate_token.token.blocks import TokenInBlock

            last_error = None
            for attempt in range(2):
                try:
                    response = await GenerateToken().token(
                        TokenInBlock(
                            appkey=self.appkey,
                            appsecretkey=self.appsecretkey,
                        )
                    ).req_async()

                    if response.block and response.block.access_token:
                        self.update_from_block(response.block)
                        if force:
                            self._record_forced_reissue()
                        logger.info("Token refreshed successfully (async, force=%s)", force)
                        return True
                except Exception as e:
                    last_error = e
                    if attempt < 1:
                        await asyncio.sleep(1)

            logger.error(f"Async token refresh failed after 2 attempts: {last_error}")
            return False


_accepts_kwarg = provider_accepts_kwarg
