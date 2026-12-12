
from typing import Callable, Optional, Dict, Any
import aiohttp

from programgarden_core.exceptions import TrRequestDataNotFoundException
from .blocks import (
    G3204InBlock,
    G3204OutBlock,
    G3204OutBlock1,
    G3204Request,
    G3204Response,
    G3204ResponseHeader
)
from ....tr_base import OccursReqAbstract, TRRequestAbstract
from ....tr_helpers import GenericTR
from programgarden_finance.ls.config import URLS
from programgarden_finance.ls.status import RequestStatus
import logging

logger = logging.getLogger("programgarden.ls.overseas_stock.chart.g3204")


class TrG3204(TRRequestAbstract, OccursReqAbstract):

    def __init__(
        self,
        request_data: G3204Request,
    ):
        super().__init__(
            rate_limit_count=request_data.options.rate_limit_count,
            rate_limit_seconds=request_data.options.rate_limit_seconds,
            on_rate_limit=request_data.options.on_rate_limit,
            rate_limit_key=request_data.options.rate_limit_key,
        )
        self.request_data = request_data

        if not isinstance(self.request_data, G3204Request):
            raise TrRequestDataNotFoundException()

        self._generic = GenericTR[G3204Response](self.request_data, self._build_response, url=URLS.CHART_URL)

    def req(self) -> G3204Response:
        return self._generic.req()

    def _build_response(self, resp: Optional[object], resp_json: Optional[Dict[str, Any]], resp_headers: Optional[Dict[str, Any]], exc: Optional[Exception]) -> G3204Response:
        resp_json = resp_json or {}
        block_data = resp_json.get("g3204OutBlock")
        block1_data = resp_json.get("g3204OutBlock1", [])

        status = getattr(resp, "status", getattr(resp, "status_code", None)) if resp is not None else None
        is_error_status = status is not None and status >= 400

        header = None
        if exc is None and resp_headers and not is_error_status:
            header = G3204ResponseHeader.model_validate(resp_headers)

        parsed_block = None
        parsed_block1: list[G3204OutBlock1] = []
        if exc is None and not is_error_status:
            if block_data is not None:
                parsed_block = G3204OutBlock.model_validate(block_data)
            parsed_block1 = [G3204OutBlock1.model_validate(item) for item in block1_data]

        error_msg: Optional[str] = None
        if exc is not None:
            error_msg = str(exc)
            logger.error(f"g3204 request failed: {exc}")
        elif is_error_status:
            error_msg = f"HTTP {status}"
            if resp_json.get("rsp_msg"):
                error_msg = f"{error_msg}: {resp_json['rsp_msg']}"
            logger.error(f"g3204 request failed with status: {error_msg}")

        result = G3204Response(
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

    def occurs_req(self, callback: Optional[Callable[[Optional[G3204Response], RequestStatus], None]] = None, delay: int = 1) -> list[G3204Response]:
        def _updater(req_data, resp: G3204Response):
            if resp.header is None or resp.block is None:
                raise ValueError("g3204 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["g3204InBlock"].cts_date = resp.block.cts_date
            req_data.body["g3204InBlock"].cts_info = resp.block.cts_info

        return self._generic.occurs_req(_updater, callback=callback, delay=delay)

    async def req_async(self) -> G3204Response:
        return await self._generic.req_async()

    async def _req_async_with_session(self, session: aiohttp.ClientSession) -> G3204Response:
        if hasattr(self._generic, "_req_async_with_session"):
            return await self._generic._req_async_with_session(session)

        return await self._generic.req_async()

    async def occurs_req_async(self, callback: Optional[Callable[[Optional[G3204Response], RequestStatus], None]] = None, delay: int = 1) -> list[G3204Response]:
        def _updater(req_data, resp: G3204Response):
            if resp.header is None or resp.block is None:
                raise ValueError("g3204 response missing continuation data")
            req_data.header.tr_cont_key = resp.header.tr_cont_key
            req_data.header.tr_cont = resp.header.tr_cont
            req_data.body["g3204InBlock"].cts_date = resp.block.cts_date
            req_data.body["g3204InBlock"].cts_info = resp.block.cts_info

        return await self._generic.occurs_req_async(_updater, callback=callback, delay=delay)


__all__ = [
    TrG3204,
    G3204InBlock,
    G3204OutBlock,
    G3204OutBlock1,
    G3204Request,
    G3204Response,
    G3204ResponseHeader
]
