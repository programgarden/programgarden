
from abc import ABC, abstractmethod
import asyncio
import logging
import threading
import time
from typing import Any, Callable, Dict, Literal, Optional, TypeVar

import aiohttp
import requests

from programgarden_finance.ls.models import SetupOptions
from programgarden_finance.ls.token_manager import TokenManager

from .status import RequestStatus

logger = logging.getLogger("programgarden.ls.tr_base")

_clock = time.monotonic

INFLIGHT_HOLD_CAP_SECONDS = 30.0
INFLIGHT_POLL_SECONDS = 0.05


TRresponse = TypeVar("TRresponse")


_ACCOUNT_RATE_REGISTRY: Dict[str, dict] = {}


class _RateBucket:

    def __init__(self, count: int, seconds: float, key: str):
        self.count = count
        self.seconds = seconds
        shared = _ACCOUNT_RATE_REGISTRY.get(key)
        if shared is None:
            lock = threading.RLock()
            shared = {"lock": lock, "cond": threading.Condition(lock), "timestamps": []}
            _ACCOUNT_RATE_REGISTRY[key] = shared
        self._lock = shared["lock"]
        self._cond = shared["cond"]
        self.timestamps: list[float] = shared["timestamps"]

    def _cleanup(self) -> None:
        now = _clock()
        with self._lock:
            self.timestamps[:] = [
                ts for ts in self.timestamps
                if now - ts < self.seconds
            ]
            try:
                self._cond.notify_all()
            except Exception:
                pass

    def acquire(self) -> None:
        with self._cond:
            while True:
                self._cleanup()
                if len(self.timestamps) < self.count:
                    self.timestamps.append(_clock())
                    try:
                        self._cond.notify_all()
                    except Exception:
                        pass
                    return
                oldest = min(self.timestamps)
                wait_time = self.seconds - (_clock() - oldest)
                if wait_time <= 0:
                    continue
                self._cond.wait(wait_time)

    async def acquire_async(self) -> None:
        while True:
            await asyncio.to_thread(self._cleanup)
            with self._lock:
                if len(self.timestamps) < self.count:
                    self.timestamps.append(_clock())
                    try:
                        self._cond.notify_all()
                    except Exception:
                        pass
                    return
                oldest = min(self.timestamps)
                wait_time = self.seconds - (_clock() - oldest)
                if wait_time <= 0:
                    continue
            await asyncio.sleep(wait_time)


class TRRequestAbstract(ABC):

    _shared_rate_data: Dict[str, dict] = {}

    def __init__(
        self,
        rate_limit_count: int,
        rate_limit_seconds: float,
        on_rate_limit: Literal["stop", "wait"] = "wait",
        rate_limit_key: Optional[str] = None,
        account_rate_limit_count: Optional[int] = None,
        account_rate_limit_seconds: Optional[int] = None,
        account_rate_limit_key: Optional[str] = None,
        rate_limit_from_reply: bool = False,
    ):
        super().__init__()

        if rate_limit_key:
            shared = TRRequestAbstract._shared_rate_data.get(rate_limit_key)
            if shared is None:
                shared = {
                    "lock": threading.RLock(),
                    "cond": None,
                    "timestamps": [],
                    "inflight": [],
                }
                shared["cond"] = threading.Condition(shared["lock"])
                TRRequestAbstract._shared_rate_data[rate_limit_key] = shared

            self._lock = shared["lock"]
            self._sync_cond = shared["cond"]
            self.request_timestamps = shared["timestamps"]
            self._inflight = shared.setdefault("inflight", [])
        else:
            self._lock = threading.RLock()
            self._sync_cond = threading.Condition(self._lock)
            self.request_timestamps: list[float] = []
            self._inflight: list[float] = []

        self.rate_limit_count = rate_limit_count
        self.rate_limit_seconds = rate_limit_seconds
        self.rate_limit_from_reply = bool(rate_limit_from_reply)

        if on_rate_limit not in ("stop", "wait"):
            raise ValueError("on_rate_limit must be 'stop' or 'wait'")
        self.on_rate_limit = on_rate_limit

        self._account_bucket: Optional[_RateBucket] = None
        if account_rate_limit_key and account_rate_limit_count and account_rate_limit_seconds:
            self._account_bucket = _RateBucket(
                count=account_rate_limit_count,
                seconds=account_rate_limit_seconds,
                key=account_rate_limit_key,
            )

    def _build_json_body(self, request_data):

        def _serialize(value):
            if value is None:
                return None

            if hasattr(value, "model_dump") and callable(getattr(value, "model_dump")):
                return value.model_dump()

            if isinstance(value, (list, tuple)):
                return [
                    _serialize(v) for v in value
                ]

            if isinstance(value, dict):
                return {k: _serialize(v) for k, v in value.items()}

            return value

        body = {}
        for code, data in getattr(request_data, "body", {}).items():
            body[code] = _serialize(data)

        return body

    async def execute_async_with_session(self, session: aiohttp.ClientSession, url: str, request_data, timeout: int = 10):
        try:
            if self.on_rate_limit == "stop":
                if self.is_rate_limited():
                    raise ValueError("Rate limit exceeded")
                stamp = await self.record_request_async()
            else:
                stamp = await self.wait_until_available_async()
            if self.rate_limit_from_reply:
                self._mark_inflight(stamp)

            try:
                headers = request_data.header.model_dump(by_alias=True)
                jsons = self._build_json_body(request_data)

                async with session.post(
                    url=url,
                    headers=headers,
                    json=jsons,
                ) as response:
                    if self.rate_limit_from_reply:
                        self._anchor_window_at_reply(stamp)

                    try:
                        response_json = await response.json()
                    except aiohttp.ContentTypeError:
                        response_json = None

                    headers = dict(response.headers)

                    if response.status >= 400:
                        return response, response_json or {}, headers

                    response.raise_for_status()
                    return response, response_json, headers
            finally:
                if self.rate_limit_from_reply:
                    self._release_inflight(stamp)

        except aiohttp.ClientError as e:
            raise e

    def execute_sync(self, url: str, request_data, timeout: int = 10):
        try:
            if self.on_rate_limit == "stop":
                if self.is_rate_limited():
                    raise ValueError("Rate limit exceeded")
                stamp = self.record_request()
            else:
                stamp = self.wait_until_available()
            if self.rate_limit_from_reply:
                self._mark_inflight(stamp)

            try:
                resp = requests.post(
                    url=url,
                    headers=request_data.header.model_dump(by_alias=True),
                    json=self._build_json_body(request_data),
                    timeout=timeout,
                )
                if self.rate_limit_from_reply:
                    self._anchor_window_at_reply(stamp)
            finally:
                if self.rate_limit_from_reply:
                    self._release_inflight(stamp)

            try:
                response_json = resp.json()
            except ValueError:
                response_json = None

            headers = dict(resp.headers)

            if resp.status_code >= 400:
                return resp, response_json or {}, headers

            resp.raise_for_status()
            return resp, response_json, headers

        except requests.RequestException as e:
            logger.error(f"동기 요청 실패: {e}")
            raise

    def is_rate_limited(self) -> bool:
        with self._lock:
            self.cleanup_timestamps()
            return len(self.request_timestamps) >= self.rate_limit_count

    def cleanup_timestamps(self) -> None:

        now = _clock()
        with self._lock:
            new_list = [
                ts for ts in self.request_timestamps
                if now - ts < self.rate_limit_seconds
                or (ts in self._inflight and now - ts < INFLIGHT_HOLD_CAP_SECONDS)
            ]
            self.request_timestamps[:] = new_list
            self._inflight[:] = [ts for ts in self._inflight if now - ts < INFLIGHT_HOLD_CAP_SECONDS]

            try:
                self._sync_cond.notify_all()
            except Exception:
                pass

    def _mark_inflight(self, stamp: Optional[float]) -> None:
        if stamp is None:
            return
        with self._lock:
            if stamp in self.request_timestamps and stamp not in self._inflight:
                self._inflight.append(stamp)

    def _release_inflight(self, stamp: Optional[float]) -> None:
        if stamp is None:
            return
        with self._lock:
            try:
                self._inflight.remove(stamp)
            except ValueError:
                return
            try:
                self._sync_cond.notify_all()
            except Exception:
                pass

    def _next_release_in(self, now: float) -> float:
        waits = []
        for ts in self.request_timestamps:
            if ts in self._inflight:
                waits.append(min(INFLIGHT_POLL_SECONDS, ts + INFLIGHT_HOLD_CAP_SECONDS - now))
            else:
                waits.append(ts + self.rate_limit_seconds - now)
        return min(waits)

    def _anchor_window_at_reply(self, stamp: Optional[float]) -> None:
        with self._lock:
            if stamp is not None:
                try:
                    self.request_timestamps.remove(stamp)
                except ValueError:
                    pass
                try:
                    self._inflight.remove(stamp)
                except ValueError:
                    pass
            self.request_timestamps.append(_clock())
            try:
                self._sync_cond.notify_all()
            except Exception:
                pass

    def record_request(self) -> float:
        with self._lock:
            self.cleanup_timestamps()
            stamp = _clock()
            self.request_timestamps.append(stamp)

            try:
                self._sync_cond.notify_all()
            except Exception:
                pass
            return stamp

    async def record_request_async(self) -> float:

        return await asyncio.to_thread(self.record_request)

    def wait_until_available(self) -> float:

        if self._account_bucket is not None:
            self._account_bucket.acquire()

        with self._sync_cond:
            while True:
                self.cleanup_timestamps()
                if len(self.request_timestamps) < self.rate_limit_count:
                    stamp = _clock()
                    self.request_timestamps.append(stamp)
                    try:
                        self._sync_cond.notify_all()
                    except Exception:
                        pass
                    return stamp

                wait_time = self._next_release_in(_clock())
                if wait_time <= 0:
                    continue
                self._sync_cond.wait(wait_time)

    async def wait_until_available_async(self) -> float:
        if self._account_bucket is not None:
            await self._account_bucket.acquire_async()

        while True:
            await asyncio.to_thread(self.cleanup_timestamps)
            with self._lock:

                if len(self.request_timestamps) < self.rate_limit_count:

                    stamp = _clock()
                    self.request_timestamps.append(stamp)

                    try:
                        self._sync_cond.notify_all()
                    except Exception:
                        pass
                    return stamp

                wait_time = self._next_release_in(_clock())

                if wait_time <= 0:
                    continue

            await asyncio.sleep(wait_time)

    @abstractmethod
    async def req_async(self, **kwargs) -> TRresponse:
        pass

    @abstractmethod
    def req(self, **kwargs) -> TRresponse:
        pass


class RetryReqAbstract(ABC):

    @abstractmethod
    def retry_req(
        self,
        callback: Callable[[Optional[TRresponse], RequestStatus], None],
        max_retries: int = 3,
        delay: int = 5
    ) -> TRresponse:
        pass

    @abstractmethod
    async def retry_req_async(
        self,
        callback: Callable[[Optional[TRresponse], RequestStatus], None],
        max_retries: int = 3,
        delay: int = 5
    ) -> TRresponse:
        pass


class OccursReqAbstract(ABC):

    @abstractmethod
    def occurs_req(
        self,
        callback: Optional[Callable[[Optional[TRresponse], RequestStatus], None]] = None,
        delay: int = 1
    ):
        pass

    @abstractmethod
    async def occurs_req_async(self, callback: Optional[Callable[[Optional[TRresponse], RequestStatus], None]] = None, delay: int = 1):
        pass


class TRAccnoAbstract(TRRequestAbstract, RetryReqAbstract):
    """"""


class TROrderAbstract(TRRequestAbstract):
    """"""


def set_tr_header_options(
    token_manager: TokenManager,
    header: Optional[Any],
    options: Optional[SetupOptions],
    request_data: Any,
) -> None:

    if header:
        request_data.header = header

    req_header = getattr(request_data, "header", None)
    if not getattr(req_header, "authorization", None):
        request_data.header.authorization = token_manager.get_bearer_token()

    if options:
        request_data.options = options

    req_options = getattr(request_data, "options", None)
    if req_options is None:
        request_data.options = SetupOptions()
        req_options = request_data.options

    req_options.token_manager = token_manager

    appkey = getattr(token_manager, "appkey", None)
    base_key = getattr(req_options, "rate_limit_key", None)
    if appkey and base_key and not str(base_key).startswith(f"{appkey}:"):
        req_options.rate_limit_key = f"{appkey}:{base_key}"
