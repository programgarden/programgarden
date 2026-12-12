import asyncio
import logging
import time
from typing import Any, Callable, Dict, Optional, Sequence, Set, Tuple, TypeVar, Generic

import aiohttp

from programgarden_core.exceptions import TokenNotFoundException
from programgarden_finance.ls.config import URLS

logger = logging.getLogger("programgarden.ls.tr_helpers")
from programgarden_finance.ls.status import RequestStatus
from programgarden_finance.ls.token_manager import TokenManager
from programgarden_finance.ls.token_errors import (
    TokenFailureKind,
    TokenReissueLimitExceeded,
    classify_token_failure,
)
from .tr_base import TRAccnoAbstract
from . import poll_gate as _poll_gate


R = TypeVar("R")


ResponseBuilder = Callable[[Optional[object], Optional[dict], Optional[dict], Optional[Exception]], R]


TRANSIENT_RETRY_DELAYS: Tuple[float, ...] = (0.5, 1.5, 3.0)
TOKEN_REISSUE_RETRY_MAX = 2

DEFAULT_OCCURS_MAX_PAGES = 100


def transient_retry_delays(retries: Optional[int]) -> Tuple[float, ...]:
    if retries is None:
        return TRANSIENT_RETRY_DELAYS
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise ValueError("transient_retries must be None or a non-negative integer")
    if retries > len(TRANSIENT_RETRY_DELAYS):
        raise ValueError(
            f"transient_retries must not exceed {len(TRANSIENT_RETRY_DELAYS)}"
        )
    return TRANSIENT_RETRY_DELAYS[:retries]


def _page_failed(response: object) -> bool:
    return bool(getattr(response, "error_msg", None))


def _continuation_key(response: object) -> Optional[str]:
    header = getattr(response, "header", None)
    if header is None or getattr(header, "tr_cont", None) != "Y":
        return None
    return getattr(header, "tr_cont_key", "") or ""


def occurs_complete(pages: Sequence[object]) -> bool:
    if not pages:
        return False
    if any(_page_failed(page) for page in pages):
        return False
    header = getattr(pages[-1], "header", None)
    return header is not None and getattr(header, "tr_cont", None) != "Y"


_MUTATING_URL_SUFFIX = "/order"


class ResponseParseException(Exception):

    def __init__(self, original: Exception):
        self.original = original
        super().__init__(f"response parse error: {original}")


class GenericTR(TRAccnoAbstract, Generic[R]):

    def __init__(self, request_data: object, response_builder: ResponseBuilder, url: str = URLS.ACCNO_URL):
        super().__init__(
            rate_limit_count=request_data.options.rate_limit_count,
            rate_limit_seconds=request_data.options.rate_limit_seconds,
            on_rate_limit=request_data.options.on_rate_limit,
            rate_limit_key=request_data.options.rate_limit_key,
            account_rate_limit_count=getattr(request_data.options, "account_rate_limit_count", None),
            account_rate_limit_seconds=getattr(request_data.options, "account_rate_limit_seconds", None),
            account_rate_limit_key=getattr(request_data.options, "account_rate_limit_key", None),
            rate_limit_from_reply=bool(getattr(request_data.options, "rate_limit_from_reply", False)),
        )
        self.request_data = request_data
        self._response_builder = response_builder
        self._url = url
        options = getattr(request_data, "options", None)
        self._token_manager: Optional[TokenManager] = getattr(options, "token_manager", None)

    @property
    def _is_mutating(self) -> bool:
        return self._url.rstrip("/").endswith(_MUTATING_URL_SUFFIX)

    def _transient_delays(self) -> Tuple[float, ...]:
        options = getattr(self.request_data, "options", None)
        return transient_retry_delays(getattr(options, "transient_retries", None))

    @property
    def _log_failures(self) -> bool:
        options = getattr(self.request_data, "options", None)
        return bool(getattr(options, "log_failures", True))

    def _note_order_path(self) -> None:
        if not self._is_mutating:
            return
        try:
            _poll_gate.note_order(getattr(self._token_manager, "appkey", None))
        except Exception:
            pass

    async def _execute_async_with_retry(self, session: aiohttp.ClientSession) -> Tuple[Optional[object], Optional[dict], Optional[dict]]:
        self._note_order_path()
        transient_attempts = 0
        reissues = 0
        delays = self._transient_delays()

        while True:
            generation = self._token_generation()
            exc: Optional[BaseException] = None
            resp = resp_json = resp_headers = None
            try:
                resp, resp_json, resp_headers = await self.execute_async_with_session(
                    session, self._url, self.request_data, timeout=10
                )
            except Exception as e:
                exc = e

            kind = classify_token_failure(resp, resp_json, exc)
            detail = self._failure_detail(resp, resp_json, exc)

            if kind is TokenFailureKind.TOKEN_INVALID and reissues < TOKEN_REISSUE_RETRY_MAX:
                if await self._force_reissue_async(generation, kind, detail):
                    reissues += 1
                    continue

            elif kind is TokenFailureKind.TRANSIENT and not self._is_mutating:
                if transient_attempts < len(delays):
                    delay = delays[transient_attempts]
                    transient_attempts += 1
                    if self._log_failures:
                        logger.warning(
                            "%s 일시 실패 — %.1f초 후 재시도 (%d/%d): %s",
                            self._url, delay, transient_attempts, len(delays),
                            detail,
                        )
                    await asyncio.sleep(delay)
                    continue
                if (
                    exc is None
                    and transient_attempts > 0
                    and reissues < TOKEN_REISSUE_RETRY_MAX
                    and self._token_manager is not None
                ):
                    if await self._force_reissue_async(generation, kind, detail):
                        reissues += 1
                        continue

            if exc is not None:
                raise exc
            return resp, resp_json, resp_headers

    def _execute_sync_with_retry(self) -> Tuple[Optional[object], Optional[dict], Optional[dict]]:
        self._note_order_path()
        transient_attempts = 0
        reissues = 0
        delays = self._transient_delays()

        while True:
            generation = self._token_generation()
            exc: Optional[BaseException] = None
            resp = resp_json = resp_headers = None
            try:
                resp, resp_json, resp_headers = self.execute_sync(
                    self._url, self.request_data, timeout=10
                )
            except Exception as e:
                exc = e

            kind = classify_token_failure(resp, resp_json, exc)
            detail = self._failure_detail(resp, resp_json, exc)

            if kind is TokenFailureKind.TOKEN_INVALID and reissues < TOKEN_REISSUE_RETRY_MAX:
                if self._force_reissue_sync(generation, kind, detail):
                    reissues += 1
                    continue

            elif kind is TokenFailureKind.TRANSIENT and not self._is_mutating:
                if transient_attempts < len(delays):
                    delay = delays[transient_attempts]
                    transient_attempts += 1
                    if self._log_failures:
                        logger.warning(
                            "%s 일시 실패 — %.1f초 후 재시도 (%d/%d): %s",
                            self._url, delay, transient_attempts, len(delays),
                            detail,
                        )
                    time.sleep(delay)
                    continue
                if (
                    exc is None
                    and transient_attempts > 0
                    and reissues < TOKEN_REISSUE_RETRY_MAX
                    and self._token_manager is not None
                ):
                    if self._force_reissue_sync(generation, kind, detail):
                        reissues += 1
                        continue

            if exc is not None:
                raise exc
            return resp, resp_json, resp_headers

    def _token_generation(self) -> Optional[int]:
        if self._token_manager is None:
            return None
        return getattr(self._token_manager, "token_generation", None)

    def _log_reissue_reason(self, kind: TokenFailureKind, detail: str) -> None:
        if kind is TokenFailureKind.TOKEN_INVALID:
            logger.warning(
                "%s — 응답이 토큰 무효를 알렸다. 재시도 없이 즉시 재발급한다: %s",
                self._url, detail,
            )
        else:
            logger.warning(
                "%s — 간격 재시도를 모두 소진했다. 마지막으로 토큰을 재발급해 본다: %s",
                self._url, detail,
            )

    def _force_reissue_sync(
        self, generation: Optional[int], kind: TokenFailureKind, detail: str
    ) -> bool:
        if self._token_manager is None:
            return False
        self._log_reissue_reason(kind, detail)
        try:
            refreshed = self._token_manager.force_reissue(observed_generation=generation)
        except TokenReissueLimitExceeded:
            raise
        except Exception as e:
            logger.error(f"토큰 강제 재발급 실패(sync): {e}")
            return False
        if not refreshed:
            logger.error("토큰 강제 재발급이 새 토큰을 만들지 못했다(sync).")
            return False
        self._update_authorization_header()
        return True

    async def _force_reissue_async(
        self, generation: Optional[int], kind: TokenFailureKind, detail: str
    ) -> bool:
        if self._token_manager is None:
            return False
        self._log_reissue_reason(kind, detail)
        try:
            refreshed = await self._token_manager.force_reissue_async(
                observed_generation=generation
            )
        except TokenReissueLimitExceeded:
            raise
        except Exception as e:
            logger.error(f"토큰 강제 재발급 실패(async): {e}")
            return False
        if not refreshed:
            logger.error("토큰 강제 재발급이 새 토큰을 만들지 못했다(async).")
            return False
        self._update_authorization_header()
        return True

    @staticmethod
    def _failure_detail(
        resp: Optional[object],
        resp_json: Optional[Dict[str, Any]],
        exc: Optional[BaseException] = None,
    ) -> str:
        if exc is not None:
            return f"{type(exc).__name__}: {exc}"
        status = getattr(resp, "status", getattr(resp, "status_code", None)) if resp is not None else None
        rsp_cd = rsp_msg = ""
        if isinstance(resp_json, dict):
            rsp_cd = str(resp_json.get("rsp_cd") or "")
            rsp_msg = str(resp_json.get("rsp_msg") or resp_json.get("error_msg") or "")
        return f"HTTP {status} rsp_cd={rsp_cd or '-'} rsp_msg={rsp_msg or '-'}"

    def _update_authorization_header(self) -> None:
        if self._token_manager is None or not hasattr(self.request_data, "header"):
            return

        try:
            self.request_data.header.authorization = self._token_manager.get_bearer_token()
        except TokenNotFoundException:
            pass

    def _build_result(self, resp, resp_json, resp_headers) -> R:
        try:
            result: R = self._response_builder(resp, resp_json, resp_headers, None)
        except Exception as e:
            raise ResponseParseException(e) from e
        if hasattr(result, "raw_data"):
            result.raw_data = resp
        return result

    async def req_async(self, session: Optional[aiohttp.ClientSession] = None) -> R:
        if session is not None:
            return await self._req_async_with_session(session)
        try:
            async with aiohttp.ClientSession() as session:
                resp, resp_json, resp_headers = await self._execute_async_with_retry(session)
                return self._build_result(resp, resp_json, resp_headers)

        except ResponseParseException as e:
            if self._log_failures:
                logger.error(f"GenericTR 응답 파싱 중 예외: {e.original}")
            return self._response_builder(None, None, None, e)
        except Exception as e:
            if self._log_failures:
                logger.error(f"GenericTR 비동기 요청 중 예외: {e}")
            return self._response_builder(None, None, None, e)

    async def _req_async_with_session(self, session: aiohttp.ClientSession) -> R:
        try:
            resp, resp_json, resp_headers = await self._execute_async_with_retry(session)
            return self._build_result(resp, resp_json, resp_headers)

        except ResponseParseException as e:
            if self._log_failures:
                logger.error(f"GenericTR._req_async_with_session 응답 파싱 중 예외: {e.original}")
            return self._response_builder(None, None, None, e)
        except Exception as e:
            if self._log_failures:
                logger.error(f"GenericTR._req_async_with_session 비동기 요청 중 예외: {e}")
            return self._response_builder(None, None, None, e)

    def req(self) -> R:
        try:
            resp, resp_json, resp_headers = self._execute_sync_with_retry()
            return self._build_result(resp, resp_json, resp_headers)

        except ResponseParseException as e:
            logger.error(f"GenericTR 응답 파싱 중 예외: {e.original}")
            return self._response_builder(None, None, None, e)
        except Exception as e:
            logger.error(f"GenericTR 동기 요청 중 예외: {e}")
            return self._response_builder(None, None, None, e)


    async def retry_req_async(self, callback: Callable[[Optional[R], RequestStatus], None], max_retries: int = 3, delay: int = 2):
        response: Optional[R] = None
        for attempt in range(max_retries):
            callback(None, RequestStatus.REQUEST)
            response = await self.req_async()

            if getattr(response, "error_msg", None) is not None:
                callback(response, RequestStatus.FAIL)
            else:
                callback(response, RequestStatus.RESPONSE)

            if attempt < max_retries - 1:
                await asyncio.sleep(delay)
            else:
                callback(None, RequestStatus.COMPLETE)

        callback(None, RequestStatus.CLOSE)
        return response

    def retry_req(self, callback: Callable[[Optional[R], RequestStatus], None], max_retries: int = 3, delay: int = 2):
        response: Optional[R] = None
        for attempt in range(max_retries):
            callback(None, RequestStatus.REQUEST)
            response = self.req()

            if getattr(response, "error_msg", None) is not None:
                callback(response, RequestStatus.FAIL)
            else:
                callback(response, RequestStatus.RESPONSE)

            if attempt < max_retries - 1:
                import time

                time.sleep(delay)
            else:
                callback(None, RequestStatus.COMPLETE)

        callback(None, RequestStatus.CLOSE)
        return response

    def occurs_req(self, continuation_updater: Callable[[object, R], None], callback: Optional[Callable[[Optional[R], RequestStatus], None]] = None, delay: int = 1) -> list[R]:
        results: list[R] = []

        callback and callback(None, RequestStatus.REQUEST)
        response = self.req()
        callback and callback(response, RequestStatus.RESPONSE)
        results.append(response)

        while getattr(response.header, "tr_cont", "N") == "Y":
            callback and callback(response, RequestStatus.OCCURS_REQUEST)

            import time

            time.sleep(delay)

            try:
                continuation_updater(self.request_data, response)
            except Exception as e:
                logger.error(f"occurs continuation_updater failed: {e}")
                callback and callback(None, RequestStatus.FAIL)
                break

            response = self.req()

            if getattr(response, "error_msg", None) is not None:
                callback and callback(response, RequestStatus.FAIL)
                break

            results.append(response)
            callback and callback(response, RequestStatus.RESPONSE)

        callback and callback(None, RequestStatus.COMPLETE)
        callback and callback(None, RequestStatus.CLOSE)
        return results

    async def occurs_req_async(self, continuation_updater: Callable[[object, R], None], callback: Optional[Callable[[Optional[R], RequestStatus], None]] = None, delay: int = 1) -> list[R]:
        results: list[R] = []

        async with aiohttp.ClientSession() as session:
            callback and callback(None, RequestStatus.REQUEST)
            response = await self._req_async_with_session(session)
            callback and callback(response, RequestStatus.RESPONSE)
            results.append(response)

            while getattr(response.header, "tr_cont", "N") == "Y":
                callback and callback(response, RequestStatus.OCCURS_REQUEST)

                await asyncio.sleep(delay)

                try:
                    continuation_updater(self.request_data, response)
                except Exception as e:
                    logger.error(f"occurs continuation_updater failed: {e}")
                    callback and callback(None, RequestStatus.FAIL)
                    break

                response = await self._req_async_with_session(session)

                if getattr(response, "error_msg", None) is not None:
                    callback and callback(response, RequestStatus.FAIL)
                    break

                results.append(response)
                callback and callback(response, RequestStatus.RESPONSE)

            callback and callback(None, RequestStatus.COMPLETE)
            await session.close()
            callback and callback(None, RequestStatus.CLOSE)
            return results

    @staticmethod
    def _continuation_stop_reason(
        key: str, seen_keys: Set[str], pages: int, max_pages: int
    ) -> Optional[str]:
        if not key.strip():
            return "continuation requested without tr_cont_key"
        if key in seen_keys:
            return "continuation key repeated"
        if pages >= max_pages:
            return f"page limit {max_pages} reached"
        return None

    def _log_continuation_stop(self, reason: str, pages: int) -> None:
        tr_cd = getattr(getattr(self.request_data, "header", None), "tr_cd", "?")
        logger.error(
            "%s continuation stopped after %d page(s): %s — result is incomplete",
            tr_cd, pages, reason,
        )

    def header_occurs_req(
        self,
        callback: Optional[Callable[[Optional[R], RequestStatus], None]] = None,
        delay: float = 1,
        max_pages: int = DEFAULT_OCCURS_MAX_PAGES,
    ) -> list[R]:
        if max_pages < 1:
            raise ValueError("max_pages must be at least 1")
        header = self.request_data.header
        initial = (header.tr_cont, header.tr_cont_key)
        results: list[R] = []
        seen_keys: Set[str] = set()
        try:
            callback and callback(None, RequestStatus.REQUEST)
            response = self.req()
            results.append(response)
            while True:
                if _page_failed(response):
                    callback and callback(response, RequestStatus.FAIL)
                    break
                callback and callback(response, RequestStatus.RESPONSE)
                key = _continuation_key(response)
                if key is None:
                    break
                reason = self._continuation_stop_reason(key, seen_keys, len(results), max_pages)
                if reason is not None:
                    self._log_continuation_stop(reason, len(results))
                    callback and callback(response, RequestStatus.FAIL)
                    break
                seen_keys.add(key)
                callback and callback(response, RequestStatus.OCCURS_REQUEST)
                time.sleep(delay)
                header.tr_cont = "Y"
                header.tr_cont_key = key
                response = self.req()
                results.append(response)
        finally:
            header.tr_cont, header.tr_cont_key = initial

        callback and callback(None, RequestStatus.COMPLETE)
        callback and callback(None, RequestStatus.CLOSE)
        return results

    async def header_occurs_req_async(
        self,
        callback: Optional[Callable[[Optional[R], RequestStatus], None]] = None,
        delay: float = 1,
        max_pages: int = DEFAULT_OCCURS_MAX_PAGES,
    ) -> list[R]:
        if max_pages < 1:
            raise ValueError("max_pages must be at least 1")
        header = self.request_data.header
        initial = (header.tr_cont, header.tr_cont_key)
        results: list[R] = []
        seen_keys: Set[str] = set()
        try:
            async with aiohttp.ClientSession() as session:
                callback and callback(None, RequestStatus.REQUEST)
                response = await self._req_async_with_session(session)
                results.append(response)
                while True:
                    if _page_failed(response):
                        callback and callback(response, RequestStatus.FAIL)
                        break
                    callback and callback(response, RequestStatus.RESPONSE)
                    key = _continuation_key(response)
                    if key is None:
                        break
                    reason = self._continuation_stop_reason(key, seen_keys, len(results), max_pages)
                    if reason is not None:
                        self._log_continuation_stop(reason, len(results))
                        callback and callback(response, RequestStatus.FAIL)
                        break
                    seen_keys.add(key)
                    callback and callback(response, RequestStatus.OCCURS_REQUEST)
                    await asyncio.sleep(delay)
                    header.tr_cont = "Y"
                    header.tr_cont_key = key
                    response = await self._req_async_with_session(session)
                    results.append(response)
        finally:
            header.tr_cont, header.tr_cont_key = initial

        callback and callback(None, RequestStatus.COMPLETE)
        callback and callback(None, RequestStatus.CLOSE)
        return results
