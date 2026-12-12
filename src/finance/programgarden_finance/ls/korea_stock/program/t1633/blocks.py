
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr
from requests import Response

from ....models import BlockRequestHeader, BlockResponseHeader, SetupOptions


class T1633RequestHeader(BlockRequestHeader):
    pass


class T1633ResponseHeader(BlockResponseHeader):
    pass


class T1633InBlock(BaseModel):

    gubun: Literal["0", "1"] = Field(
        ...,
        title="구분 (Market division)",
        description=(
            "Market division. '0' = 거래소 (KOSPI exchange / KRX), "
            "'1' = 코스닥 (KOSDAQ). Required. "
            "NOTE: encoding matches t1632 but is OPPOSITE to t1631 — "
            "t1631 uses '1' for 거래소 and '2' for KOSDAQ. "
            "Do not copy-paste t1631 inputs here. Length 1."
        ),
        examples=["0", "1"],
    )
    gubun1: Literal["0", "1"] = Field(
        ...,
        title="금액수량구분 (Amount/quantity mode)",
        description=(
            "Amount or quantity mode. '0' = 금액 (amount), "
            "'1' = 수량 (quantity). Required. Length 1."
        ),
        examples=["0", "1"],
    )
    gubun2: Literal["0", "1"] = Field(
        default="0",
        title="수치누적구분 (Value/cumulative mode)",
        description=(
            "Value or cumulative mode. '0' = 수치 (raw value), "
            "'1' = 누적 (cumulative). Both values are valid per LS spec. "
            "Differs from t1632 which fixes this field at Literal['1']. "
            "Defaults to '0'."
        ),
        examples=["0", "1"],
    )
    gubun3: Literal["1", "2", "3"] = Field(
        default="1",
        title="일주월구분 (Period unit)",
        description=(
            "Period unit selector. '1' = 일 (daily), '2' = 주 (weekly), "
            "'3' = 월 (monthly). All three values valid per LS spec. "
            "Differs from t1632 which fixes this field at Literal['1']. "
            "Defaults to '1'."
        ),
        examples=["1", "2", "3"],
    )
    fdate: str = Field(
        ...,
        title="from일자 (From-date YYYYMMDD)",
        description=(
            "From-date period bound. YYYYMMDD format, 8 numeric digits. "
            "Strict pattern (^\\d{8}$) rejects typos and non-numeric inputs "
            "(e.g., '2023-01-01', '202301', 'abcdefgh') immediately. Required."
        ),
        examples=["20230101", "20230619", "19990101"],
        pattern=r"^\d{8}$",
    )
    tdate: str = Field(
        ...,
        title="to일자 (To-date YYYYMMDD)",
        description=(
            "To-date period bound. YYYYMMDD format, 8 numeric digits. "
            "Strict pattern (^\\d{8}$) rejects typos and non-numeric inputs "
            "immediately. Must form a valid range with ``fdate`` (server-side "
            "validation by LS — not enforced client-side). Required."
        ),
        examples=["20230619", "20231231", "20240101"],
        pattern=r"^\d{8}$",
    )
    gubun4: Literal["0", "1"] = Field(
        default="0",
        title="직전대비증감구분 (Prior-period change mode)",
        description=(
            "Prior-period change mode. '0' = Default (raw value), "
            "'1' = 직전대비증감 (change from prior period). t1632 has no "
            "equivalent field. Defaults to '0'. Length 1."
        ),
        examples=["0", "1"],
    )
    date: str = Field(
        default=" ",
        title="날짜CTS (Date continuation cursor)",
        description=(
            "Date continuation cursor. Length 8 (YYYYMMDD) for subsequent "
            "pages, or a single space ' ' for the first request. "
            "Per the LS official example payload, the first request uses "
            "exactly one space character (NOT empty string). For subsequent "
            "pages use the value from ``T1633OutBlock.date`` (the "
            "continuation marker returned in the previous response). "
            "Unlike t1632 which pages by date + time, t1633 pages by date "
            "alone — there is no ``time`` cursor."
        ),
        examples=[" ", "20230102", "20230619"],
    )
    exchgubun: Literal["K", "N", "U"] = Field(
        default="K",
        title="거래소구분코드 (Exchange division code)",
        description=(
            "Exchange division code. 'K' = KRX, 'N' = NXT, 'U' = 통합 "
            "(unified). Pydantic validates strictly — only 'K', 'N', 'U' are "
            "accepted; empty string and other values are rejected. Defaults to 'K'. Length 1."
        ),
        examples=["K", "N", "U"],
    )


class T1633Request(BaseModel):

    header: T1633RequestHeader = T1633RequestHeader(
        content_type="application/json; charset=utf-8",
        authorization="",
        tr_cd="t1633",
        tr_cont="N",
        tr_cont_key="",
        mac_address="",
    )
    body: Dict[Literal["t1633InBlock"], T1633InBlock]
    options: SetupOptions = SetupOptions(
        rate_limit_count=1,
        rate_limit_seconds=1,
        on_rate_limit="wait",
        rate_limit_key="t1633",
    )


class T1633OutBlock(BaseModel):

    date: str = Field(
        default="",
        title="날짜CTS (Date continuation cursor)",
        description=(
            "Date continuation cursor. Length 8 (YYYYMMDD). Used to "
            "request the next page when ``tr_cont='Y'``. Empty string "
            "when not continuing."
        ),
        examples=["20230102", ""],
    )
    idx: int = Field(
        default=0,
        title="IDX (Continuation index)",
        description=(
            "Internal continuation index returned by LS. Length 4. "
            "Scale and exact role are not documented by LS — consume as "
            "reported. Not fed back into subsequent requests (t1633 pages "
            "by ``date`` only)."
        ),
        examples=[115, 0],
    )


class T1633OutBlock1(BaseModel):

    date: str = Field(
        default="",
        title="일자 (Trade date YYYYMMDD)",
        description="Trade date for this row. Length 8 (YYYYMMDD).",
        examples=["20230619", "20230616"],
    )
    jisu: float = Field(
        default=0.0,
        title="KP200 (KP200 index value)",
        description="KP200 index value for this period bucket. Length 10.2 (LS scale). Changed by LS Securities on 2026-06-13 (field width 6.2→10.2).",
        examples=[329.85, 345.17, 1006.59],
    )
    sign: str = Field(
        default="",
        title="대비구분 (Change sign)",
        description=(
            "Change direction indicator. Length 1. The LS spec for t1633 "
            "does not publish an enum mapping for this field — consume the "
            "raw value as reported by LS without assuming any symbol mapping."
        ),
        examples=["2", "5", "3"],
    )
    change: float = Field(
        default=0.0,
        title="대비 (Change from prior)",
        description="Change from the prior period. Length 10.2 (LS scale). Changed by LS Securities on 2026-06-13 (field width 6.2→10.2).",
        examples=[16.32, 1.98, 0.0, -2.30],
    )
    tot3: int = Field(
        default=0,
        title="전체순매수 (Total net-buy)",
        description=(
            "Total net-buy for this period bucket. Length 12. The LS "
            "spec does not publish a server-side computation formula — "
            "consume as reported."
        ),
        examples=[6441, 391, 0],
    )
    tot1: int = Field(
        default=0,
        title="전체매수 (Total buy)",
        description="Total buy for this period bucket. Length 12.",
        examples=[6921, 917, 0],
    )
    tot2: int = Field(
        default=0,
        title="전체매도 (Total sell)",
        description="Total sell for this period bucket. Length 12.",
        examples=[480, 526, 0],
    )
    cha3: int = Field(
        default=0,
        title="차익순매수 (Arbitrage net-buy)",
        description=(
            "Arbitrage net-buy for this period bucket. Length 12. The LS "
            "spec does not publish a server-side computation formula — "
            "consume as reported."
        ),
        examples=[0, 109],
    )
    cha1: int = Field(
        default=0,
        title="차익매수 (Arbitrage buy)",
        description="Arbitrage buy for this period bucket. Length 12.",
        examples=[0, 109],
    )
    cha2: int = Field(
        default=0,
        title="차익매도 (Arbitrage sell)",
        description="Arbitrage sell for this period bucket. Length 12.",
        examples=[0],
    )
    bcha3: int = Field(
        default=0,
        title="비차익순매수 (Non-arbitrage net-buy)",
        description=(
            "Non-arbitrage net-buy for this period bucket. Length 12. "
            "The LS spec does not publish a server-side computation "
            "formula — consume as reported."
        ),
        examples=[6441, 282, 0],
    )
    bcha1: int = Field(
        default=0,
        title="비차익매수 (Non-arbitrage buy)",
        description="Non-arbitrage buy for this period bucket. Length 12.",
        examples=[6921, 808, 0],
    )
    bcha2: int = Field(
        default=0,
        title="비차익매도 (Non-arbitrage sell)",
        description="Non-arbitrage sell for this period bucket. Length 12.",
        examples=[480, 526, 0],
    )
    volume: int = Field(
        default=0,
        title="거래량 (Volume)",
        description="Trading volume for this period bucket. Length 12.",
        examples=[245, 153589, 0],
    )


class T1633Response(BaseModel):

    header: Optional[T1633ResponseHeader] = None
    cont_block: Optional[T1633OutBlock] = Field(
        default=None,
        title="t1633OutBlock (Continuation marker)",
        description=(
            "Continuation cursor for tr_cont paging. Present when the "
            "response contains data. Use ``cont_block.date`` in the next "
            "request when ``tr_cont='Y'``."
        ),
    )
    block: List[T1633OutBlock1] = Field(
        default_factory=list,
        title="t1633OutBlock1 (Period-bucketed program-trading trend rows)",
        description=(
            "Result rows as reported by LS. Row meaning and array "
            "ordering are not documented in the LS public spec."
        ),
    )
    status_code: Optional[int] = Field(default=None, title="HTTP status code")
    rsp_cd: str = ""
    rsp_msg: str = ""
    error_msg: Optional[str] = Field(default=None, title="Error message")

    _raw_data: Optional[Response] = PrivateAttr(default=None)

    @property
    def raw_data(self) -> Optional[Response]:
        return self._raw_data

    @raw_data.setter
    def raw_data(self, raw_resp: Response) -> None:
        self._raw_data = raw_resp
