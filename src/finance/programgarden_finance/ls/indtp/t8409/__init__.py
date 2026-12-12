from typing import Callable, Optional, Dict, Any

import aiohttp

from programgarden_core.exceptions import TrRequestDataNotFoundException
import logging

logger = logging.getLogger("programgarden.ls.indtp.t8409")
from .blocks import (
    T8409InBlock,
    T8409OutBlock,
    T8409OutBlock1,
    T8409Request,
    T8409Response,
    T8409RequestHeader,
    T8409ResponseHeader,
)
from ...tr_base import OccursReqAbstract, TRRequestAbstract
from ...tr_helpers import GenericTR
from programgarden_finance.ls.config import URLS
from programgarden_finance.ls.status import RequestStatus


class TrT8409(TRRequestAbstract, OccursReqAbstract):

    def __init__(
        self,
        request_data: T8409Request,
    ):
        super().__init__(
            rate_limit_count=request_data.options.rate_limit_count,
            rate_limit_seconds=request_data.options.rate_limit_seconds,
            on_rate_limit=request_data.options.on_rate_limit,
            rate_limit_key=request_data.options.rate_limit_key,
        )
        self.request_data = request_data

        if not isinstance(self.request_data, T8409Request):
            raise TrRequestDataNotFoundException()

        self._generic: GenericTR[T8409Response] = GenericTR[T8409Response](self.request_data, self._build_response, url=URLS.KOREA_STOCK_INDTP_CHART_URL)

    def _build_response(self, resp: Optional[object], resp_json: Optional[Dict[str, Any]], resp_headers: Optional[Dict[str, Any]], exc: Optional[Exception]) -> T8409Response:
        resp_json = resp_json or {}
        cont_block_data = resp_json.get("t8409OutBlock", None)
        block_data = resp_json.get("t8409OutBlock1", [])

        status = getattr(resp, "status", getattr(resp, "status_code", None)) if resp is not None else None
        is_error_status = status is not None and status >= 400

        header = None
        if exc is None and resp_headers and not is_error_status:
            header = T8409ResponseHeader.model_validate(resp_headers)

        parsed_cont_block: Optional[T8409OutBlock] = None
        parsed_block: list[T8409OutBlock1] = []
        if exc is None and not is_error_status:
            if cont_block_data is not None:
                parsed_cont_block = T8409OutBlock.model_validate(cont_block_data)
            parsed_block = [T8409OutBlock1.model_validate(item) for item in block_data]

        error_msg: Optional[str] = None
        if exc is not None:
            error_msg = str(exc)
            logger.error(f"t8409 request failed: {exc}")
        elif is_error_status:
            error_msg = f"HTTP {status}"
            if resp_json.get("rsp_msg"):
                error_msg = f"{error_msg}: {resp_json['rsp_msg']}"
            logger.error(f"t8409 request failed with status: {error_msg}")

        result = T8409Response(
            header=header,
            cont_block=parsed_cont_block,
            block=parsed_block,
            rsp_cd=resp_json.get("rsp_cd", ""),
            rsp_msg=resp_json.get("rsp_msg", ""),
            status_code=status,
            error_msg=error_msg,
        )
        if resp is not None:
            result.raw_data = resp
        return result

    def req(self) -> T8409Response:
        return self._generic.req()

    async def req_async(self) -> T8409Response:
        return await self._generic.req_async()

    async def _req_async_with_session(self, session: aiohttp.ClientSession) -> T8409Response:
        if hasattr(self._generic, "_req_async_with_session"):
            return await self._generic._req_async_with_session(session)

        return await self._generic.req_async()

    def occurs_req(self, callback: Optional[Callable[[Optional[T8409Response], RequestStatus], None]] = None, delay: int = 1) -> list[T8409Response]:
        def _updater(req_data, resp: T8409Response):
            if resp.header is None or resp.cont_block is None:
                raise ValueError("t8409 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["t8409InBlock"].cts_date = resp.cont_block.cts_date
            req_data.body["t8409InBlock"].cts_time = resp.cont_block.cts_time

        return self._generic.occurs_req(_updater, callback=callback, delay=delay)

    async def occurs_req_async(self, callback: Optional[Callable[[Optional[T8409Response], RequestStatus], None]] = None, delay: int = 1) -> list[T8409Response]:
        def _updater(req_data, resp: T8409Response):
            if resp.header is None or resp.cont_block is None:
                raise ValueError("t8409 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["t8409InBlock"].cts_date = resp.cont_block.cts_date
            req_data.body["t8409InBlock"].cts_time = resp.cont_block.cts_time

        return await self._generic.occurs_req_async(_updater, callback=callback, delay=delay)


__all__ = [
    TrT8409,
    T8409InBlock,
    T8409OutBlock,
    T8409OutBlock1,
    T8409Request,
    T8409Response,
    T8409RequestHeader,
    T8409ResponseHeader,
]
