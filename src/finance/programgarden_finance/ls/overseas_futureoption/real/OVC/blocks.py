
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator
from websockets import Response

from ....models import BlockRealRequestHeader, BlockRealResponseHeader


class OVCRealRequestHeader(BlockRealRequestHeader):
    pass


class OVCRealResponseHeader(BlockRealResponseHeader):
    pass


class OVCRealRequestBody(BaseModel):

    tr_cd: str = Field(
        default="OVC",
        title="거래 CD (TR code)",
        description="Fixed TR code identifier for this subscription. Always 'OVC'.",
        examples=["OVC"],
    )
    tr_key: Optional[str] = Field(
        default=None,
        max_length=8,
        title="단축코드 (Short futures symbol, 8-char space-padded)",
        description=(
            "Short overseas-futures contract symbol used as the WS "
            "subscription key (typically root + expiry, e.g. 'ESZ25', "
            "'NQU26'). Right-padded with spaces to 8 characters by the "
            "validator."
        ),
        examples=["ESZ25   ", "NQU26   "],
    )

    @field_validator("tr_key", mode="before")
    def ensure_trailing_8_spaces(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v)[:8]
        return s.ljust(8)

    model_config = ConfigDict(validate_assignment=True)


class OVCRealRequest(BaseModel):
    header: OVCRealRequestHeader = Field(
        OVCRealRequestHeader(
            token="",
            tr_type="1"
        ),
        title="요청 헤더 데이터 블록 (Request header block)",
        description="OVC WebSocket subscription header block (token + tr_type)."
    )
    body: OVCRealRequestBody = Field(
        ...,
        title="입력 데이터 블록 (Input body block)",
        description="OVC (overseas-futures trade tape) input body — TR code and 8-char space-padded futures symbol.",
    )


class OVCRealResponseBody(BaseModel):

    symbol: str = Field(
        ...,
        title="종목코드 (Symbol / contract code)",
        description=(
            "Overseas-futures contract code (root + expiry, e.g. 'ESZ25', "
            "'NQU26')."
        ),
        examples=["ESZ25", "NQU26"],
    )
    ovsdate: str = Field(
        ...,
        title="체결일자(현지) (Execution date — local exchange)",
        description="Execution date at the local exchange in YYYYMMDD format.",
        examples=["20260505"],
    )
    kordate: str = Field(
        ...,
        title="체결일자(한국) (Execution date — Korea local time)",
        description="Execution date in Korea local time, YYYYMMDD format.",
        examples=["20260506"],
    )
    trdtm: str = Field(
        ...,
        title="체결시간(현지) (Execution time — local exchange)",
        description="Execution time at the local exchange in HHMMSS format.",
        examples=["093015"],
    )
    kortm: str = Field(
        ...,
        title="체결시간(한국) (Execution time — Korea local time)",
        description="Execution time in Korea local time, HHMMSS format.",
        examples=["223015"],
    )
    curpr: str = Field(
        ...,
        title="체결가격 (Trade price)",
        description=(
            "Trade price for this tick. Returned as a string — decimal "
            "scale and tick-size semantics not declared in available "
            "source; consume as returned by LS."
        ),
        examples=["5025.25", "17890.50"],
    )
    ydiffpr: str = Field(
        ...,
        title="전일대비 (Change vs. previous)",
        description=(
            "Absolute price change vs. previous trading day's settle / "
            "close. Returned as a string."
        ),
        examples=["12.50", "-3.25"],
    )
    ydiffSign: str = Field(
        ...,
        title="전일대비기호 (Change-vs-previous sign code)",
        description=(
            "Sign / change-direction code vs. previous trading day. "
            "Complete enum mapping not declared in available source; "
            "consume as returned by LS."
        ),
        examples=["2", "5", "3"],
    )
    open: str = Field(
        ...,
        title="시가 (Open price)",
        description="Day's open price (string).",
        examples=["5012.75"],
    )
    high: str = Field(
        ...,
        title="고가 (High price)",
        description="Day's high price (string).",
        examples=["5040.00"],
    )
    low: str = Field(
        ...,
        title="저가 (Low price)",
        description="Day's low price (string).",
        examples=["5008.25"],
    )
    chgrate: str = Field(
        ...,
        title="등락율 (Change rate)",
        description=(
            "Percent change vs. previous trading day's settle / close, "
            "returned as a string. Scale and sign convention not declared "
            "in available source."
        ),
        examples=["0.25", "-0.06"],
    )
    trdq: str = Field(
        ...,
        title="건별체결수량 (Trade-tick quantity)",
        description="Quantity for this individual trade tick (contracts), as a string.",
        examples=["1", "5"],
    )
    totq: str = Field(
        ...,
        title="누적체결수량 (Cumulative trade quantity)",
        description="Cumulative trade quantity for the session (contracts), as a string.",
        examples=["125000"],
    )
    cgubun: str = Field(
        ...,
        title="체결구분 (Trade-side classifier)",
        description=(
            "Trade-side classifier (typically '+' = buy-side, '-' = sell-"
            "side). Complete enum not declared in available source; consume "
            "as returned by LS."
        ),
        examples=["+", "-"],
    )
    mdvolume: str = Field(
        ...,
        title="매도누적체결수량 (Cumulative sell-side trade quantity)",
        description="Cumulative sell-side trade quantity for the session (contracts), as a string.",
        examples=["62000"],
    )
    msvolume: str = Field(
        ...,
        title="매수누적체결수량 (Cumulative buy-side trade quantity)",
        description="Cumulative buy-side trade quantity for the session (contracts), as a string.",
        examples=["63000"],
    )
    ovsmkend: str = Field(
        ...,
        title="장마감일 (Market-close day flag)",
        description=(
            "Market-close-day flag for the contract. Code semantics "
            "(Y/N or date / classifier) not declared in available "
            "source; consume as returned by LS."
        ),
        examples=["N", "Y"],
    )


class OVCRealResponse(BaseModel):
    header: Optional[OVCRealResponseHeader]
    body: Optional[OVCRealResponseBody]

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
