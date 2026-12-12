
from typing import Literal, Optional

from pydantic import BaseModel, PrivateAttr, Field
from requests import Response

from ....models import BlockRequestHeader, BlockResponseHeader, SetupOptions


class CSPAT00801RequestHeader(BlockRequestHeader):
    pass


class CSPAT00801ResponseHeader(BlockResponseHeader):
    pass


class CSPAT00801InBlock1(BaseModel):

    OrgOrdNo: int = Field(
        ...,
        title="원주문번호 (Original order number)",
        description=(
            "Order number to cancel. Use the ``OrdNo`` returned by CSPAT00601 "
            "OutBlock2 for the original order, or the latest ``OrdNo`` from "
            "CSPAT00701 in a modify chain."
        ),
        examples=[1234567, 999999],
    )
    IsuNo: str = Field(
        ...,
        title="종목번호 (Issue / symbol code)",
        description=(
            "Issue code of the original order. Stock / ETF: 6-digit code or "
            "'A' + 6-digit code (simulation accounts always use 'A' + code). "
            "ELW: 'J' + 6-digit code. ETN: 'Q' + 6-digit code."
        ),
        examples=["005930", "A005930"],
    )
    OrdQty: int = Field(
        ...,
        title="주문수량 (Order quantity)",
        description=(
            "Quantity to cancel in shares. A value smaller than the open quantity "
            "of the original order is interpreted as a partial-cancel request."
        ),
        examples=[1, 10],
    )


class CSPAT00801Request(BaseModel):

    header: CSPAT00801RequestHeader = Field(
        CSPAT00801RequestHeader(
            content_type="application/json; charset=utf-8",
            authorization="",
            tr_cd="CSPAT00801",
            tr_cont="N",
            tr_cont_key="",
            mac_address=""
        ),
        title="요청 헤더 (Request header)",
        description="Request header block carrying tr_cd, authorization, and continuation flags.",
    )
    body: dict[Literal["CSPAT00801InBlock1"], CSPAT00801InBlock1] = Field(
        ...,
        title="입력 데이터 블록 (Input body)",
        description="Wrapped input block keyed by 'CSPAT00801InBlock1'.",
    )
    options: SetupOptions = Field(
        SetupOptions(
            rate_limit_count=3,
            rate_limit_seconds=1,
            on_rate_limit="wait",
            rate_limit_key="CSPAT00801"
        ),
        title="설정 옵션 (Setup options)",
        description="Pre-execution setup options (rate limit, retry behavior).",
    )


class CSPAT00801OutBlock1(BaseModel):

    RecCnt: int = Field(
        default=0,
        title="레코드갯수 (Record count)",
        description="Echoed record count.",
        examples=[0, 1],
    )
    OrgOrdNo: int = Field(
        default=0,
        title="원주문번호 (Original order number)",
        description="Echoed original order number.",
        examples=[0, 1234567],
    )
    AcntNo: str = Field(
        default="",
        title="계좌번호 (Account number)",
        description="Account number associated with the order. Length not declared in available source.",
        examples=["12345678901"],
    )
    InptPwd: str = Field(
        default="",
        title="입력비밀번호 (Input password)",
        description=(
            "Account password echoed by LS. Treat as sensitive -- avoid logging. "
            "Real production responses may mask or omit this value."
        ),
        examples=[""],
    )
    IsuNo: str = Field(
        default="",
        title="종목번호 (Issue / symbol code)",
        description="Echoed issue code.",
        examples=["005930", "A005930"],
    )
    OrdQty: int = Field(
        default=0,
        title="주문수량 (Order quantity)",
        description="Echoed cancel quantity.",
        examples=[0, 1],
    )
    CommdaCode: str = Field(
        default="",
        title="통신매체코드 (Communication medium code)",
        description=(
            "Communication channel code recorded by LS for this cancel request. "
            "Enum mapping not declared in available source -- consume as returned by LS."
        ),
        examples=[""],
    )
    GrpId: str = Field(
        default="",
        title="그룹ID (Group ID)",
        description="Order group identifier for institutional / basket orders.",
        examples=[""],
    )
    StrtgCode: str = Field(
        default="",
        title="전략코드 (Strategy code)",
        description=(
            "Strategy code for institutional / basket orders. Enum mapping not "
            "declared in available source -- consume as returned by LS."
        ),
        examples=[""],
    )
    OrdSeqNo: int = Field(
        default=0,
        title="주문회차 (Order sequence number)",
        description="Order sequence number for batched / multi-step orders.",
        examples=[0],
    )
    PtflNo: int = Field(
        default=0,
        title="포트폴리오번호 (Portfolio number)",
        description="Portfolio identifier for institutional orders.",
        examples=[0],
    )
    BskNo: int = Field(
        default=0,
        title="바스켓번호 (Basket number)",
        description="Basket identifier for institutional / basket orders.",
        examples=[0],
    )
    TrchNo: int = Field(
        default=0,
        title="트렌치번호 (Tranche number)",
        description="Tranche identifier for institutional / basket orders.",
        examples=[0],
    )
    ItemNo: int = Field(
        default=0,
        title="아이템번호 (Item number)",
        description="Item index within the order basket / tranche.",
        examples=[0],
    )


class CSPAT00801OutBlock2(BaseModel):

    RecCnt: int = Field(
        default=0,
        title="레코드갯수 (Record count)",
        description="Record count for this acknowledgment block.",
        examples=[0, 1],
    )
    OrdNo: int = Field(
        default=0,
        title="주문번호 (Order number)",
        description="LS-assigned new order number for the cancel order.",
        examples=[0, 1234569],
    )
    PrntOrdNo: int = Field(
        default=0,
        title="모주문번호 (Parent order number)",
        description="Parent order number that was cancelled.",
        examples=[0, 1234567],
    )
    OrdTime: str = Field(
        default="",
        title="주문시각 (Order time)",
        description=(
            "Time the cancel order was accepted. Format not declared in available "
            "source -- consume as returned by LS."
        ),
        examples=["", "090015123"],
    )
    OrdMktCode: str = Field(
        default="",
        title="주문시장코드 (Order market code)",
        description=(
            "Market the order was routed to. Enum mapping not declared in available "
            "source -- consume as returned by LS."
        ),
        examples=[""],
    )
    OrdPtnCode: str = Field(
        default="",
        title="주문유형코드 (Order pattern code)",
        description=(
            "Order-pattern classification. Enum mapping not declared in available "
            "source -- consume as returned by LS."
        ),
        examples=[""],
    )
    ShtnIsuNo: str = Field(
        default="",
        title="단축종목번호 (Short issue code)",
        description="Short issue code (6-digit) for the cancelled instrument.",
        examples=["005930"],
    )
    PrgmOrdprcPtnCode: str = Field(
        default="",
        title="프로그램호가유형코드 (Program order-price type code)",
        description=(
            "Program-trade order-price type. Enum mapping not declared in available "
            "source -- consume as returned by LS."
        ),
        examples=[""],
    )
    StslOrdprcTpCode: str = Field(
        default="",
        title="공매도호가구분 (Short-sale order-price type code)",
        description=(
            "Short-sale order-price classification. Enum mapping not declared in "
            "available source -- consume as returned by LS."
        ),
        examples=[""],
    )
    StslAbleYn: str = Field(
        default="",
        title="공매도가능여부 (Short-sale eligibility flag)",
        description=(
            "Whether the original order was eligible to be treated as a short sale. "
            "Enum mapping not declared in available source -- consume as returned by LS."
        ),
        examples=["", "Y", "N"],
    )
    MgntrnCode: str = Field(
        default="",
        title="신용거래코드 (Credit-trade code)",
        description=(
            "Credit-trade flag inherited from the original order. See CSPAT00601 "
            "InBlock1 for the enum mapping."
        ),
        examples=["000"],
    )
    LoanDt: str = Field(
        default="",
        title="대출일 (Loan date)",
        description="Loan origination date inherited from the original order.",
        examples=[""],
    )
    CvrgOrdTp: str = Field(
        default="",
        title="반대매매주문구분 (Forced-liquidation order type)",
        description=(
            "Forced-liquidation classification. Enum mapping not declared in "
            "available source -- consume as returned by LS."
        ),
        examples=[""],
    )
    LpYn: str = Field(
        default="",
        title="유동성공급자여부 (Liquidity-provider flag)",
        description=(
            "Whether the order originates from a registered liquidity provider. "
            "Enum mapping not declared in available source -- consume as returned by LS."
        ),
        examples=["", "Y", "N"],
    )
    MgempNo: str = Field(
        default="",
        title="관리사원번호 (Managing-staff number)",
        description="Internal staff/manager identifier recorded by LS.",
        examples=[""],
    )
    BnsTpCode: str = Field(
        default="",
        title="매매구분 (Buy/sell type code)",
        description="Buy/sell flag inherited from the original order. '1' = sell, '2' = buy.",
        examples=["1", "2"],
    )
    SpareOrdNo: int = Field(
        default=0,
        title="예비주문번호 (Reserve order number)",
        description="Spare order number for internal LS bookkeeping.",
        examples=[0],
    )
    CvrgSeqno: int = Field(
        default=0,
        title="반대매매일련번호 (Forced-liquidation sequence number)",
        description="Sequence number for forced-liquidation chains; 0 for ordinary orders.",
        examples=[0],
    )
    RsvOrdNo: int = Field(
        default=0,
        title="예약주문번호 (Reserved order number)",
        description="Reserved-order identifier; 0 when not a reserved order.",
        examples=[0],
    )
    AcntNm: str = Field(
        default="",
        title="계좌명 (Account name)",
        description="Display name of the account that placed the order.",
        examples=["홍길동", "Test Account"],
    )
    IsuNm: str = Field(
        default="",
        title="종목명 (Issue name)",
        description="Display name of the cancelled issue.",
        examples=["삼성전자", "Samsung Electronics"],
    )


class CSPAT00801Response(BaseModel):

    header: Optional[CSPAT00801ResponseHeader] = Field(
        None,
        title="응답 헤더 (Response header)",
        description="Response header block. None on transport / HTTP errors.",
    )
    block1: Optional[CSPAT00801OutBlock1] = Field(
        None,
        title="첫번째 출력 블록 (First output block -- input echo)",
        description="Input echo block (mirrors InBlock1 plus server-appended fields).",
    )
    block2: Optional[CSPAT00801OutBlock2] = Field(
        None,
        title="두번째 출력 블록 (Second output block -- cancel acknowledgment)",
        description=(
            "Cancel acknowledgment block. Contains the new LS-assigned cancel-order "
            "number plus parent order number on success."
        ),
    )
    status_code: Optional[int] = Field(
        None,
        title="HTTP 상태 코드 (HTTP status code)",
        description="HTTP status code from the request. None when no response was received.",
    )
    rsp_cd: str = Field(
        ...,
        title="응답 코드 (LS response code)",
        description="LS response code. Specific success / failure codes not declared in available source.",
    )
    rsp_msg: str = Field(
        ...,
        title="응답 메시지 (LS response message)",
        description="LS response message text.",
    )
    error_msg: Optional[str] = Field(
        None,
        title="오류 메시지 (Error message)",
        description="Error message when an exception or HTTP error occurred. None on success.",
    )

    _raw_data: Optional[Response] = PrivateAttr(default=None)

    @property
    def raw_data(self) -> Optional[Response]:
        return self._raw_data

    @raw_data.setter
    def raw_data(self, raw_resp: Response) -> None:
        self._raw_data = raw_resp
