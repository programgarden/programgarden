
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr
from requests import Response

from ...models import BlockRequestHeader, BlockResponseHeader, SetupOptions


class T8408RequestHeader(BlockRequestHeader):
    pass


class T8408ResponseHeader(BlockResponseHeader):
    pass


class T8408InBlock(BaseModel):

    shcode: str = Field(
        ...,
        title="단축코드 (Sector code)",
        description=(
            "Sector / index code (3 digits). LS example '001'. The full "
            "sector-code table is not enumerated in the available source; "
            "consume codes published by LS."
        ),
        examples=["001"],
    )
    ncnt: int = Field(
        ...,
        title="단위 (N-tick unit)",
        description="N-tick bar unit (1 = 1-tick). Declared length 4.",
        examples=[1, 10],
    )
    qrycnt: int = Field(
        ...,
        title="요청건수 (Requested row count)",
        description=(
            "Number of rows to request per page. Max 2000 (compressed) / "
            "500 (non-compressed). Declared length 4."
        ),
        examples=[1, 500],
    )
    nday: str = Field(
        ...,
        title="조회영업일수 (Business-day query mode)",
        description=(
            "'0' = unused; '>= 1' = number of business days to query. "
            "Declared length 1."
        ),
        examples=["0", "1"],
    )
    sdate: str = Field(
        default=" ",
        title="시작일자 (Start date)",
        description=(
            "Start date in 'YYYYMMDD' format. Default a single space ' ' (LS "
            "spec). When set, queries ``qrycnt`` rows back from ``edate``; set "
            "for range filtering."
        ),
        examples=[" ", "20230605"],
    )
    stime: str = Field(
        default="",
        title="시작시간 (Start time)",
        description="Start time 'HHMMSS' placeholder. Currently unused per LS spec.",
        examples=[""],
    )
    edate: str = Field(
        ...,
        title="종료일자 (End date)",
        description=(
            "End date in 'YYYYMMDD' format. First-query reference date (less "
            "than or equal to). '99999999' or today."
        ),
        examples=["99999999", "20230605"],
    )
    etime: str = Field(
        default="",
        title="종료시간 (End time)",
        description="End time 'HHMMSS' placeholder. Currently unused per LS spec.",
        examples=[""],
    )
    cts_date: str = Field(
        default=" ",
        title="연속일자 (Continuation date)",
        description=(
            "Continuation cursor (date). Empty (a single space ' ') on the "
            "first request; on follow-ups pass back the previous response's "
            "``cont_block.cts_date``. Treat as an opaque LS-defined token."
        ),
        examples=[" "],
    )
    cts_time: str = Field(
        default="",
        title="연속시간 (Continuation time)",
        description=(
            "Continuation cursor (time). Declared length 10. Empty on the "
            "first request; on follow-ups pass back the previous response's "
            "``cont_block.cts_time``. Treat as an opaque LS-defined token."
        ),
        examples=[""],
    )
    comp_yn: Literal["N", "Y"] = Field(
        default="N",
        title="압축여부 (Compression flag)",
        description=(
            "'N' = non-compressed (압축안함), 'Y' = compressed (압축)."
        ),
        examples=["N", "Y"],
    )


class T8408Request(BaseModel):

    header: T8408RequestHeader = T8408RequestHeader(
        content_type="application/json; charset=utf-8",
        authorization="",
        tr_cd="t8408",
        tr_cont="N",
        tr_cont_key="",
        mac_address=""
    )
    body: Dict[Literal["t8408InBlock"], T8408InBlock]
    options: SetupOptions = SetupOptions(
        rate_limit_count=1,
        rate_limit_seconds=1,
        on_rate_limit="wait",
        rate_limit_key="t8408"
    )


class T8408OutBlock(BaseModel):

    shcode: str = Field(
        default="",
        title="단축코드 (Sector code)",
        description="Echoed 3-digit sector code.",
        examples=["001"],
    )
    jisiga: float = Field(
        default=0.0,
        title="전일시가 (Previous-day sector index open)",
        description=(
            "Previous-day sector index OPEN — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2586.27],
    )
    jihigh: float = Field(
        default=0.0,
        title="전일고가 (Previous-day sector index high)",
        description=(
            "Previous-day sector index HIGH — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2601.38],
    )
    jilow: float = Field(
        default=0.0,
        title="전일저가 (Previous-day sector index low)",
        description=(
            "Previous-day sector index LOW — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2583.88],
    )
    jiclose: float = Field(
        default=0.0,
        title="전일종가 (Previous-day sector index close)",
        description=(
            "Previous-day sector index CLOSE — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2601.36],
    )
    jivolume: int = Field(
        default=0,
        title="전일거래량 (Previous-day volume)",
        description="Previous-day sector traded volume. Declared length 12.",
        examples=[569620],
    )
    disiga: float = Field(
        default=0.0,
        title="당일시가 (Today sector index open)",
        description=(
            "Today's sector index OPEN — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2617.43],
    )
    dihigh: float = Field(
        default=0.0,
        title="당일고가 (Today sector index high)",
        description=(
            "Today's sector index HIGH — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2617.58],
    )
    dilow: float = Field(
        default=0.0,
        title="당일저가 (Today sector index low)",
        description=(
            "Today's sector index LOW — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2610.40],
    )
    diclose: float = Field(
        default=0.0,
        title="당일종가 (Today sector index close)",
        description=(
            "Today's sector index CLOSE / last — index points, NOT a KRW "
            "price. LS scale 10.2. LS may serialize this value as a string; "
            "Pydantic auto-coerces to float."
        ),
        examples=[2610.85],
    )
    cts_date: str = Field(
        default="",
        title="연속일자 (Continuation date)",
        description=(
            "Continuation cursor (date). Feed back into "
            "``T8408InBlock.cts_date`` on the next request. Opaque token."
        ),
        examples=["20230605", ""],
    )
    cts_time: str = Field(
        default="",
        title="연속시간 (Continuation time)",
        description=(
            "Continuation cursor (time). Declared length 10. Feed back into "
            "``T8408InBlock.cts_time`` on the next request. Opaque token."
        ),
        examples=["102650", ""],
    )
    s_time: str = Field(
        default="",
        title="장시작시간 (Session start time)",
        description="Regular session start time in 'HHMMSS' format.",
        examples=["090000"],
    )
    e_time: str = Field(
        default="",
        title="장종료시간 (Session end time)",
        description="Regular session end time in 'HHMMSS' format.",
        examples=["153000"],
    )
    dshmin: str = Field(
        default="",
        title="동시호가처리시간 (Single-price auction window length)",
        description=(
            "Per LS label '분(minutes)'; exact semantics not further declared "
            "by LS spec; declared length 2 only."
        ),
        examples=["10"],
    )
    rec_count: int = Field(
        default=0,
        title="레코드카운트 (Record count)",
        description="Number of rows in OutBlock1. Declared length 7.",
        examples=[1, 500],
    )


class T8408OutBlock1(BaseModel):

    date: str = Field(
        default="",
        title="날짜 (Date)",
        description="Bar date in 'YYYYMMDD' format.",
        examples=["20230605"],
    )
    time: str = Field(
        default="",
        title="시간 (Time)",
        description="Bar time in 'HHMMSS' format.",
        examples=["102700"],
    )
    open: float = Field(
        default=0.0,
        title="시가 (Sector index open)",
        description=(
            "Bar OPEN of the sector index — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2610.85],
    )
    high: float = Field(
        default=0.0,
        title="고가 (Sector index high)",
        description=(
            "Bar HIGH of the sector index — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2610.85],
    )
    low: float = Field(
        default=0.0,
        title="저가 (Sector index low)",
        description=(
            "Bar LOW of the sector index — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2610.85],
    )
    close: float = Field(
        default=0.0,
        title="종가 (Sector index close)",
        description=(
            "Bar CLOSE of the sector index — index points, NOT a KRW price. "
            "LS scale 10.2. LS may serialize this value as a string; Pydantic "
            "auto-coerces to float."
        ),
        examples=[2610.85],
    )
    jdiff_vol: int = Field(
        default=0,
        title="거래량 (Volume)",
        description="Traded volume for the bar. Declared length 12.",
        examples=[215],
    )


class T8408Response(BaseModel):

    header: Optional[T8408ResponseHeader] = None
    cont_block: Optional[T8408OutBlock] = Field(
        None,
        title="메타/연속 데이터 (Metadata + continuation block)",
        description=(
            "Metadata (previous-day / today index OHLC, volume, session times, "
            "record count) and the continuation cursors (``cts_date`` / "
            "``cts_time``); present only when more data is available."
        ),
    )
    block: List[T8408OutBlock1] = Field(
        default_factory=list,
        title="틱 차트 행 (Tick bar rows)",
        description="List of tick bars (one per bar) for the sector index chart.",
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
