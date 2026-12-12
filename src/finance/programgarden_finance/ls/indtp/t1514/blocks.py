
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr
from requests import Response

from ...models import BlockRequestHeader, BlockResponseHeader, SetupOptions


class T1514RequestHeader(BlockRequestHeader):
    pass


class T1514ResponseHeader(BlockResponseHeader):
    pass


class T1514InBlock(BaseModel):

    upcode: str = Field(
        ...,
        title="업종코드 (Sector code)",
        description=(
            "Market sector / index code (3 digits). E.g. '001' = KOSPI "
            "composite (코스피 종합). The full sector-code table is not "
            "enumerated in the available source; consume codes published by LS."
        ),
        examples=["001", "002"],
    )
    gubun1: str = Field(
        default=" ",
        title="구분1 (Reserved — unused)",
        description="Declared '미사용항목 (unused)' by LS. Always send a single space ' '.",
        examples=[" "],
    )
    gubun2: str = Field(
        default="1",
        title="구분2 (Period type)",
        description=(
            "Period type for the trend series. '1' = 일 (daily), '2' = 주 "
            "(weekly), '3' = 월 (monthly). The LS source also lists a '분' "
            "(period) type whose numeric code is not enumerated in the "
            "available source."
        ),
        examples=["1", "2", "3"],
    )
    cts_date: str = Field(
        default="",
        title="CTS_일자 (Continuation date)",
        description=(
            "Continuation cursor for paged queries. Empty (or a single space) "
            "on the first request; on follow-ups, pass back the ``cts_date`` "
            "returned in the previous response's ``block``. Treat as an opaque "
            "LS-defined token."
        ),
        examples=["", "20230605"],
    )
    cnt: int = Field(
        default=20,
        title="조회건수 (Requested row count)",
        description="Number of period rows to request per page.",
        examples=[1, 20],
    )
    rate_gbn: Literal["1", "2"] = Field(
        default="1",
        title="비중구분 (Weight basis)",
        description=(
            "Basis used to compute the ``rate`` (거래비중) output field. "
            "'1' = 거래량비중 (volume weight), '2' = 거래대금비중 (trading-value "
            "weight)."
        ),
        examples=["1", "2"],
    )


class T1514Request(BaseModel):

    header: T1514RequestHeader = T1514RequestHeader(
        content_type="application/json; charset=utf-8",
        authorization="",
        tr_cd="t1514",
        tr_cont="N",
        tr_cont_key="",
        mac_address=""
    )
    body: Dict[Literal["t1514InBlock"], T1514InBlock]
    options: SetupOptions = SetupOptions(
        rate_limit_count=1,
        rate_limit_seconds=1,
        on_rate_limit="wait",
        rate_limit_key="t1514"
    )


class T1514OutBlock(BaseModel):

    cts_date: str = Field(
        default="",
        title="CTS_일자 (Continuation date)",
        description=(
            "Continuation key. Populated by LS only when a further page is "
            "available; pass it back as ``T1514InBlock.cts_date`` to fetch the "
            "next page. Empty when there is no more data."
        ),
        examples=["20230605", ""],
    )


class T1514OutBlock1(BaseModel):

    date: str = Field(
        default="",
        title="일자 (Date)",
        description="Period date in 'YYYYMMDD' format.",
        examples=["20230605"],
    )
    jisu: float = Field(
        default=0.0,
        title="지수 (Sector index value)",
        description="Sector index level for this period — the period close (the live/current index value for an in-session row). Decimal scale not declared in the available source; consume as returned by LS.",
        examples=[2610.62],
    )
    sign: str = Field(
        default="",
        title="전일대비구분 (Previous-day direction code)",
        description="Direction code per LS convention ('1'..'5'; 1=상한 / 2=상승 / 3=보합 / 4=하한 / 5=하락).",
        examples=["2", "3", "5"],
    )
    change: float = Field(
        default=0.0,
        title="전일대비 (Previous-day delta)",
        description="Magnitude of index change versus the previous day's close (per LS label 전일대비). Pair with ``sign`` for direction.",
        examples=[9.26, 0.0],
    )
    diff: float = Field(
        default=0.0,
        title="등락율 (Change percent)",
        description="Percent change of the sector index versus the previous day's close.",
        examples=[0.36, -0.50],
    )
    volume: int = Field(
        default=0,
        title="거래량 (Trading volume)",
        description="Traded volume of the sector for this period.",
        examples=[263165],
    )
    diff_vol: float = Field(
        default=0.0,
        title="거래증가율 (Volume-growth percent)",
        description="Volume-growth percent. Baseline (vs prior period vs average vs session) not declared in the available source; consume as returned by LS.",
        examples=[46.20, -5.30],
    )
    value1: int = Field(
        default=0,
        title="거래대금1 (Trading value 1)",
        description="Sector trading value (variant 1). Distinction from ``value2`` and currency unit not declared in the available source; consume as returned by LS.",
        examples=[3884240],
    )
    high: int = Field(
        default=0,
        title="상승 (Advancing-issue count)",
        description="Number of ADVANCING issues in the sector for this period — a breadth count, NOT a price.",
        examples=[606],
    )
    unchg: int = Field(
        default=0,
        title="보합 (Unchanged-issue count)",
        description="Number of UNCHANGED issues in the sector for this period — a breadth count, NOT a price.",
        examples=[91],
    )
    low: int = Field(
        default=0,
        title="하락 (Declining-issue count)",
        description="Number of DECLINING issues in the sector for this period — a breadth count, NOT a price.",
        examples=[253],
    )
    uprate: float = Field(
        default=0.0,
        title="상승종목비율 (Advancing-issue ratio)",
        description="Percent of issues in the sector that advanced this period.",
        examples=[63.79],
    )
    frgsvolume: int = Field(
        default=0,
        title="외인순매수 (Foreign net buy)",
        description="Foreign-investor net-buy volume for the sector. Sign convention (positive = net buy / negative = net sell) not declared in the available source; consume as returned by LS.",
        examples=[351, -120, 0],
    )
    openjisu: float = Field(
        default=0.0,
        title="시가 (Sector index open)",
        description="Sector index OPEN level for this period. Decimal scale not declared in the available source.",
        examples=[2617.43],
    )
    highjisu: float = Field(
        default=0.0,
        title="고가 (Sector index high)",
        description="Sector index HIGH level for this period (intraperiod high of the index, NOT an issue count).",
        examples=[2617.58],
    )
    lowjisu: float = Field(
        default=0.0,
        title="저가 (Sector index low)",
        description="Sector index LOW level for this period (intraperiod low of the index, NOT an issue count).",
        examples=[2610.40],
    )
    value2: int = Field(
        default=0,
        title="거래대금2 (Trading value 2)",
        description="Sector trading value (variant 2). Distinction from ``value1`` and currency unit not declared in the available source; consume as returned by LS.",
        examples=[3884240],
    )
    up: int = Field(
        default=0,
        title="상한 (Limit-up issue count)",
        description="Number of LIMIT-UP issues in the sector for this period — a breadth count, NOT a price.",
        examples=[0, 5],
    )
    down: int = Field(
        default=0,
        title="하한 (Limit-down issue count)",
        description="Number of LIMIT-DOWN issues in the sector for this period — a breadth count, NOT a price.",
        examples=[0, 3],
    )
    totjo: int = Field(
        default=0,
        title="종목수 (Total issue count)",
        description="Total number of issues in the sector for this period — a breadth count, NOT a price.",
        examples=[950],
    )
    orgsvolume: int = Field(
        default=0,
        title="기관순매수 (Institutional net buy)",
        description="Institutional net-buy volume for the sector. Sign convention not declared in the available source; consume as returned by LS.",
        examples=[1210, -800, 0],
    )
    upcode: str = Field(
        default="",
        title="업종코드 (Sector code)",
        description="Sector code echoed back for this row (matches the requested ``upcode``).",
        examples=["001"],
    )
    rate: float = Field(
        default=0.0,
        title="거래비중 (Trading weight percent)",
        description="Sector trading-weight percent. Basis depends on the request's ``rate_gbn`` (1=거래량비중 / 2=거래대금비중).",
        examples=[0.00, 12.50],
    )
    divrate: float = Field(
        default=0.0,
        title="업종배당수익률 (Sector dividend yield)",
        description="Sector dividend yield (percent).",
        examples=[0.00, 1.85],
    )


class T1514Response(BaseModel):

    header: Optional[T1514ResponseHeader] = None
    block: Optional[T1514OutBlock] = Field(
        None,
        title="연속 데이터 (Continuation block)",
        description="Continuation cursor (``cts_date``); present only when more data is available.",
    )
    block1: List[T1514OutBlock1] = Field(
        default_factory=list,
        title="기간별 추이 (Period rows)",
        description="List of period rows (one per date) for the sector trend series.",
    )
    status_code: Optional[int] = Field(
        None,
        title="HTTP 상태 코드 (HTTP status code)",
        description="HTTP status code returned for the request.",
    )
    rsp_cd: str = ""
    rsp_msg: str = ""
    error_msg: Optional[str] = Field(
        None,
        title="오류메시지 (Error message)",
        description="Error message when the request failed; ``None`` on success.",
    )

    _raw_data: Optional[Response] = PrivateAttr(default=None)

    @property
    def raw_data(self) -> Optional[Response]:
        return self._raw_data

    @raw_data.setter
    def raw_data(self, raw_resp: Response) -> None:
        self._raw_data = raw_resp
