
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator
from websockets import Response

from ....models import BlockRealRequestHeader, BlockRealResponseHeader


class WOCRealRequestHeader(BlockRealRequestHeader):
    pass


class WOCRealResponseHeader(BlockRealResponseHeader):
    pass


class WOCRealRequestBody(BaseModel):

    tr_cd: str = Field(
        default="WOC",
        title="거래 CD (TR code)",
        description="Fixed TR code identifier for this subscription. Always 'WOC'.",
        examples=["WOC"],
    )
    tr_key: Optional[str] = Field(
        default=None,
        max_length=8,
        title="단축코드 (Short option symbol, 8-char space-padded)",
        description=(
            "Short overseas-options contract symbol used as the WS "
            "subscription key. The LS-internal symbol encoding for "
            "overseas options is not declared in the available source "
            "(no ``real_WOC.py`` example script exists, unlike OVC). "
            "Right-padded with spaces to 8 characters by the validator. "
            "Pass the symbol exactly as accepted by LS — do not assume "
            "futures-style root+expiry encoding."
        ),
        examples=[""],
    )

    @field_validator("tr_key", mode="before")
    def ensure_trailing_8_spaces(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = str(v)[:8]
        return s.ljust(8)

    model_config = ConfigDict(validate_assignment=True)


class WOCRealRequest(BaseModel):
    header: WOCRealRequestHeader = Field(
        WOCRealRequestHeader(
            token="",
            tr_type="1"
        ),
        title="요청 헤더 데이터 블록 (Request header block)",
        description="WOC WebSocket subscription header block (token + tr_type)."
    )
    body: WOCRealRequestBody = Field(
        ...,
        title="입력 데이터 블록 (Input body block)",
        description="WOC (overseas-options trade tape) input body — TR code and 8-char space-padded option symbol.",
    )


class WOCRealResponseBody(BaseModel):

    symbol: str = Field(
        ...,
        title="종목코드 (Symbol / contract code)",
        description=(
            "Overseas-options contract code as returned by LS. The "
            "LS-internal symbol encoding for overseas options is not "
            "declared in the available source — consume as returned."
        ),
        examples=[""],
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
            "Trade price for this tick in the contract's quote currency. "
            "Returned as a string — decimal scale, currency unit, and "
            "tick-size semantics not declared in available source."
        ),
        examples=["0"],
    )
    ydiffpr: str = Field(
        ...,
        title="전일대비 (Change vs. previous)",
        description=(
            "Absolute price change vs. previous trading day's settle / "
            "close. Returned as a string. Sign convention not declared."
        ),
        examples=["0"],
    )
    ydiffSign: str = Field(
        ...,
        title="전일대비기호 (Change-vs-previous sign code)",
        description=(
            "Sign / change-direction code vs. previous trading day. "
            "Complete enum mapping not declared in available source; "
            "consume as returned by LS."
        ),
        examples=["3"],
    )
    open: str = Field(
        ...,
        title="시가 (Open price)",
        description="Day's open price, as a string. Scale not declared.",
        examples=["0"],
    )
    high: str = Field(
        ...,
        title="고가 (High price)",
        description="Day's high price, as a string. Scale not declared.",
        examples=["0"],
    )
    low: str = Field(
        ...,
        title="저가 (Low price)",
        description="Day's low price, as a string. Scale not declared.",
        examples=["0"],
    )
    chgrate: str = Field(
        ...,
        title="등락율 (Change rate)",
        description=(
            "Percent change vs. previous trading day's settle / close, "
            "returned as a string. Scale and sign convention not declared "
            "in available source."
        ),
        examples=["0"],
    )
    trdq: str = Field(
        ...,
        title="건별체결수량 (Trade-tick quantity)",
        description="Quantity for this individual trade tick (contracts), as a string.",
        examples=["0"],
    )
    totq: str = Field(
        ...,
        title="누적체결수량 (Cumulative trade quantity)",
        description="Cumulative trade quantity for the session (contracts), as a string.",
        examples=["0"],
    )
    cgubun: str = Field(
        ...,
        title="체결구분 (Trade-side classifier)",
        description=(
            "Trade-side classifier. Complete enum mapping not declared in "
            "available source; consume as returned by LS."
        ),
        examples=[""],
    )
    mdvolume: str = Field(
        ...,
        title="매도누적체결수량 (Cumulative sell-side trade quantity)",
        description="Cumulative sell-side trade quantity for the session (contracts), as a string.",
        examples=["0"],
    )
    msvolume: str = Field(
        ...,
        title="매수누적체결수량 (Cumulative buy-side trade quantity)",
        description="Cumulative buy-side trade quantity for the session (contracts), as a string.",
        examples=["0"],
    )
    ovsmkend: str = Field(
        ...,
        title="장마감일 (Market-close day flag)",
        description=(
            "Market-close-day flag for the contract. Code semantics "
            "(Y/N or date / classifier) not declared in available source; "
            "consume as returned by LS."
        ),
        examples=[""],
    )


class WOCRealResponse(BaseModel):
    header: Optional[WOCRealResponseHeader]
    body: Optional[WOCRealResponseBody]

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
