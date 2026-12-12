from typing import Callable, Optional, Dict, Any

import aiohttp

from programgarden_core.exceptions import TrRequestDataNotFoundException
import logging

logger = logging.getLogger("programgarden.ls.indtp.t1514")
from .blocks import (
    T1514InBlock,
    T1514OutBlock,
    T1514OutBlock1,
    T1514Request,
    T1514Response,
    T1514ResponseHeader,
)
from ...tr_base import OccursReqAbstract, TRRequestAbstract
from ...tr_helpers import GenericTR
from programgarden_finance.ls.config import URLS
from programgarden_finance.ls.status import RequestStatus


class TrT1514(TRRequestAbstract, OccursReqAbstract):

    def __init__(
        self,
        request_data: T1514Request,
    ):
        super().__init__(
            rate_limit_count=request_data.options.rate_limit_count,
            rate_limit_seconds=request_data.options.rate_limit_seconds,
            on_rate_limit=request_data.options.on_rate_limit,
            rate_limit_key=request_data.options.rate_limit_key,
        )
        self.request_data = request_data

        if not isinstance(self.request_data, T1514Request):
            raise TrRequestDataNotFoundException()

        self._generic: GenericTR[T1514Response] = GenericTR[T1514Response](self.request_data, self._build_response, url=URLS.KOREA_STOCK_INDTP_URL)

    def _build_response(self, resp: Optional[object], resp_json: Optional[Dict[str, Any]], resp_headers: Optional[Dict[str, Any]], exc: Optional[Exception]) -> T1514Response:
        resp_json = resp_json or {}
        block_data = resp_json.get("t1514OutBlock", None)
        block1_data = resp_json.get("t1514OutBlock1", [])

        status = getattr(resp, "status", getattr(resp, "status_code", None)) if resp is not None else None
        is_error_status = status is not None and status >= 400

        header = None
        if exc is None and resp_headers and not is_error_status:
            header = T1514ResponseHeader.model_validate(resp_headers)

        parsed_block: Optional[T1514OutBlock] = None
        parsed_block1: list[T1514OutBlock1] = []
        if exc is None and not is_error_status:
            if block_data is not None:
                parsed_block = T1514OutBlock.model_validate(block_data)
            parsed_block1 = [T1514OutBlock1.model_validate(item) for item in block1_data]

        error_msg: Optional[str] = None
        if exc is not None:
            error_msg = str(exc)
            logger.error(f"t1514 request failed: {exc}")
        elif is_error_status:
            error_msg = f"HTTP {status}"
            if resp_json.get("rsp_msg"):
                error_msg = f"{error_msg}: {resp_json['rsp_msg']}"
            logger.error(f"t1514 request failed with status: {error_msg}")

        result = T1514Response(
            header=header,
            block=parsed_block,
            block1=parsed_block1,
            rsp_cd=resp_json.get("rsp_cd", ""),
            rsp_msg=resp_json.get("rsp_msg", ""),
            status_code=status,
            error_msg=error_msg,
        )
        if resp is not None:
            result.raw_data = resp
        return result

    def req(self) -> T1514Response:
        return self._generic.req()

    async def req_async(self) -> T1514Response:
        return await self._generic.req_async()

    async def _req_async_with_session(self, session: aiohttp.ClientSession) -> T1514Response:
        if hasattr(self._generic, "_req_async_with_session"):
            return await self._generic._req_async_with_session(session)

        return await self._generic.req_async()

    def occurs_req(self, callback: Optional[Callable[[Optional[T1514Response], RequestStatus], None]] = None, delay: int = 1) -> list[T1514Response]:
        def _updater(req_data, resp: T1514Response):
            if resp.header is None or resp.block is None:
                raise ValueError("t1514 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["t1514InBlock"].cts_date = resp.block.cts_date

        return self._generic.occurs_req(_updater, callback=callback, delay=delay)

    async def occurs_req_async(self, callback: Optional[Callable[[Optional[T1514Response], RequestStatus], None]] = None, delay: int = 1) -> list[T1514Response]:
        def _updater(req_data, resp: T1514Response):
            if resp.header is None or resp.block is None:
                raise ValueError("t1514 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["t1514InBlock"].cts_date = resp.block.cts_date

        return await self._generic.occurs_req_async(_updater, callback=callback, delay=delay)


__all__ = [
    TrT1514,
    T1514InBlock,
    T1514OutBlock,
    T1514OutBlock1,
    T1514Request,
    T1514Response,
    T1514ResponseHeader,
]
