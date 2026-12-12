
from typing import Optional
from pydantic import BaseModel, Field, PrivateAttr
from websockets import Response

from ....models import BlockRealRequestHeader, BlockRealResponseHeader
from ..SC1.blocks import SC1RealResponseBody


class SC3RealRequestHeader(BlockRealRequestHeader):
    pass


class SC3RealResponseHeader(BlockRealResponseHeader):
    pass


class SC3RealRequestBody(BaseModel):

    tr_cd: str = Field(
        default="SC3",
        title="거래 CD (TR code)",
        description="Fixed TR code identifier for this subscription. Always 'SC3'.",
        examples=["SC3"],
    )
    tr_key: Optional[str] = Field(
        default=None,
        max_length=8,
        title="단축코드 (Short symbol code, optional)",
        description=(
            "Optional short symbol code. SC0..SC4 subscriptions are "
            "account-scoped (``tr_type='1'``) so this is typically left "
            "blank."
        ),
        examples=["", "005930"],
    )


class SC3RealRequest(BaseModel):
    header: SC3RealRequestHeader = Field(
        SC3RealRequestHeader(token="", tr_type="1"),
        title="요청 헤더 (Request header)",
        description="SC3 WebSocket subscription header block (token + tr_type; tr_type='1' register account / '2' unregister)."
    )
    body: SC3RealRequestBody = Field(
        SC3RealRequestBody(tr_cd="SC3", tr_key=""),
        title="요청 바디 (Request body)",
        description="SC3 input body — TR code 'SC3' for stock-order cancel-confirm events; tr_key empty (account-level subscription)."
    )


class SC3RealResponseBody(SC1RealResponseBody):
    pass


class SC3RealResponse(BaseModel):
    header: Optional[SC3RealResponseHeader]
    body: Optional[SC3RealResponseBody]

    rsp_cd: str = Field(..., title="응답 코드 (Response code)")
    rsp_msg: str = Field(..., title="응답 메시지 (Response message)")
    error_msg: Optional[str] = Field(None, title="오류 메시지 (Error message)")
    _raw_data: Optional[Response] = PrivateAttr(default=None)

    @property
    def raw_data(self) -> Optional[Response]:
        return self._raw_data

    @raw_data.setter
    def raw_data(self, raw_resp: Response) -> None:
        self._raw_data = raw_resp
