
from typing import Literal, Optional
from pydantic import AliasChoices, BaseModel, Field, PrivateAttr
from websockets import Response

from ....models import BlockRealRequestHeader, BlockRealResponseHeader


class TC1RealRequestHeader(BlockRealRequestHeader):
    pass


class TC1RealResponseHeader(BlockRealResponseHeader):
    tr_cd: str = Field(
        ...,
        title="거래 CD (TR code)",
        description="LS-side TR code echoed in the response header. Always 'TC1' for this stream.",
        examples=["TC1"],
    )


class TC1RealRequestBody(BaseModel):

    tr_cd: str = Field(
        default="TC1",
        title="거래 CD (TR code)",
        description="Fixed TR code identifier for this subscription. Always 'TC1'.",
        examples=["TC1"],
    )
    tr_key: Optional[str] = Field(
        default=None,
        max_length=8,
        title="단축코드 (Short futures symbol, optional)",
        description=(
            "Optional short overseas-futures contract symbol. May be left "
            "empty for account-wide subscription (the example script does "
            "not set it). Max 8 characters."
        ),
        examples=["", "ESZ25   "],
    )


class TC1RealRequest(BaseModel):
    header: TC1RealRequestHeader = Field(
        TC1RealRequestHeader(
            token="",
            tr_type="1"
        ),
        title="요청 헤더 데이터 블록 (Request header block)",
        description="TC1 WebSocket subscription header block (token + tr_type)."
    )
    body: TC1RealRequestBody = Field(
        ...,
        title="입력 데이터 블록 (Input body block)",
        description=(
            "TC1 input body — TR code and optional symbol key (account-wide "
            "subscription if omitted)."
        ),
    )


class TC1RealResponseBody(BaseModel):

    lineseq: str = Field(
        ...,
        title="라인일련번호 (Line sequence number)",
        description="Line-level sequence number assigned by LS for the push frame.",
        examples=["1", "0001"],
    )
    key: str = Field(
        ...,
        title="KEY (LS-side push key)",
        description="LS-side push key associated with this event; consume as returned by LS.",
        examples=["12345678901"],
    )
    user: str = Field(
        ...,
        title="조작자ID (Operator ID)",
        description="Operator (user) ID that originated the order action.",
        examples=["USER01"],
    )
    svc_id: str = Field(
        ...,
        title="서비스ID (Service ID)",
        description=(
            "Service-ID classifier. 'HO01' = order ACK (주문ACK), 'HO04' = "
            "order pending (주문Pending)."
        ),
        examples=["HO01", "HO04"],
    )
    ordr_dt: str = Field(
        ...,
        title="주문일자 (Order date)",
        description="Order date in YYYYMMDD format.",
        examples=["20260506"],
    )
    brn_cd: str = Field(
        ...,
        title="지점번호 (Branch number)",
        description="LS branch number; consume as returned by LS.",
        examples=["001"],
    )
    ordr_no: str = Field(
        ...,
        title="주문번호 (Order number)",
        description="Assigned order number for this event, as a string.",
        examples=["100001"],
    )
    orgn_ordr_no: str = Field(
        ...,
        title="원주문번호 (Original order number)",
        description="Original order number this event references (0 / blank when not applicable).",
        examples=["0", "100001"],
    )
    mthr_ordr_no: str = Field(
        ...,
        title="모주문번호 (Parent order number)",
        description="Parent order number for grouped orders; consume as returned by LS.",
        examples=["0"],
    )
    ac_no: str = Field(
        ...,
        title="계좌번호 (Account number)",
        description="Account number the event belongs to. Placeholder used in examples — never real.",
        examples=["12345678901"],
    )
    is_cd: str = Field(
        ...,
        title="종목코드 (Symbol / contract code)",
        description="Overseas-futures contract code for the order (root + expiry).",
        examples=["ESZ25", "NQU26"],
    )
    s_b_ccd: str = Field(
        ...,
        title="매도매수유형 (Sell/buy classifier)",
        description="Sell/buy classifier. '1' = sell (매도), '2' = buy (매수).",
        examples=["1", "2"],
    )
    ordr_ccd: str = Field(
        ...,
        title="정정취소유형 (New/modify/cancel classifier)",
        description="Order-action classifier. '1' = new (신규), '2' = modify (정정), '3' = cancel (취소).",
        examples=["1", "2", "3"],
    )
    ordr_typ_cd: Literal["1", "2", "3", "4"] = Field(
        ...,
        title="주문유형코드 (Order-type code)",
        description=(
            "Order-type code. '1' = market (시장가), '2' = limit (지정가), "
            "'3' = Stop Market, '4' = Stop Limit."
        ),
        examples=["1", "2", "3", "4"],
    )
    ordr_typ_prd_ccd: str = Field(
        ...,
        title="주문기간코드 (Order time-in-force / period code)",
        description=(
            "Order time-in-force / period code. Complete enum mapping not "
            "declared in available source; consume as returned by LS."
        ),
        examples=["0"],
    )
    ordr_aplc_strt_dt: str = Field(
        ...,
        title="주문적용시작일자 (Order effective start date)",
        description="Order effective start date in YYYYMMDD format.",
        examples=["20260506"],
    )
    ordr_aplc_end_dt: str = Field(
        ...,
        title="주문적용종료일자 (Order effective end date)",
        description="Order effective end date in YYYYMMDD format.",
        examples=["20260506"],
    )
    ordr_prc: float = Field(
        ...,
        title="주문가격 (Order price)",
        description=(
            "Order price in the contract's quote currency. Decimal scale "
            "and tick semantics not declared in available source — consume "
            "as returned by LS."
        ),
        examples=[0.0, 5025.25],
    )
    cndt_ordr_prc: float = Field(
        ...,
        title="주문조건가격 (Conditional / stop trigger price)",
        description=(
            "Conditional (stop) trigger price for Stop Market / Stop Limit "
            "orders; 0.0 for market / limit. Scale not declared."
        ),
        examples=[0.0, 5020.00],
    )
    ordr_q: int = Field(
        ...,
        title="주문수량 (Order quantity)",
        description="Order quantity in contracts.",
        examples=[1, 5],
    )
    ordr_tm: str = Field(
        ...,
        title="주문시간 (Order time)",
        description=(
            "Order time stamp. Format / time zone not declared in available "
            "source."
        ),
        examples=["093015"],
    )
    userid: str = Field(
        ...,
        title="사용자ID (User ID)",
        description="LS user ID associated with the order.",
        examples=["USER01"],
    )
    xrc_rsv_tp_code: str = Field(
        default="",
        validation_alias=AliasChoices("xrc_rsv_tp_code", "xrc_rsv_tcp_code"),
        title="행사예약구분코드 (Option exercise reservation code)",
        description=(
            "'1' = option exercise reservation (옵션행사예약), '0' = not an exercise reservation (옵션행사예약아님). The guide names this field ``xrc_rsv_tp_code``; Both spellings are read into this attribute; '' when absent."
        ),
        examples=["0", "1"],
    )


class TC1RealResponse(BaseModel):
    header: Optional[TC1RealResponseHeader]
    body: Optional[TC1RealResponseBody]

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
