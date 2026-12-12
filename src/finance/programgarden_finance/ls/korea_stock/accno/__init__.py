
from typing import Optional
from programgarden_finance.ls.tr_base import set_tr_header_options
from programgarden_finance.ls.models import SetupOptions
from programgarden_finance.ls.token_manager import TokenManager

from .CSPAQ22200 import TrCSPAQ22200
from .CSPAQ22200.blocks import (
    CSPAQ22200InBlock1,
    CSPAQ22200Request,
    CSPAQ22200RequestHeader,
)
from .CSPAQ12300 import TrCSPAQ12300
from .CSPAQ12300.blocks import (
    CSPAQ12300InBlock1,
    CSPAQ12300Request,
    CSPAQ12300RequestHeader,
)
from .CSPAQ13700 import TrCSPAQ13700
from .CSPAQ13700.blocks import (
    CSPAQ13700InBlock1,
    CSPAQ13700Request,
    CSPAQ13700RequestHeader,
)
from .CDPCQ04700 import TrCDPCQ04700
from .CDPCQ04700.blocks import (
    CDPCQ04700InBlock1,
    CDPCQ04700Request,
    CDPCQ04700RequestHeader,
)
from .FOCCQ33600 import TrFOCCQ33600
from .FOCCQ33600.blocks import (
    FOCCQ33600InBlock1,
    FOCCQ33600Request,
    FOCCQ33600RequestHeader,
)
from .CSPAQ12200 import TrCSPAQ12200
from .CSPAQ12200.blocks import (
    CSPAQ12200InBlock1,
    CSPAQ12200Request,
    CSPAQ12200RequestHeader,
)
from .CSPAQ00600 import TrCSPAQ00600
from .CSPAQ00600.blocks import (
    CSPAQ00600InBlock1,
    CSPAQ00600Request,
    CSPAQ00600RequestHeader,
)
from .CSPBQ00200 import TrCSPBQ00200
from .CSPBQ00200.blocks import (
    CSPBQ00200InBlock1,
    CSPBQ00200Request,
    CSPBQ00200RequestHeader,
)
from .t0424 import TrT0424
from .t0424.blocks import (
    T0424InBlock,
    T0424Request,
    T0424RequestHeader,
)
from .t0425 import TrT0425
from .t0425.blocks import (
    T0425InBlock,
    T0425Request,
    T0425RequestHeader,
)

from programgarden_core.korea_alias import require_korean_alias


class Accno:

    def __init__(self, token_manager: TokenManager):
        if not token_manager:
            raise ValueError("token_manager is required")
        self.token_manager = token_manager

    @require_korean_alias
    def cspaq22200(
        self,
        body: CSPAQ22200InBlock1 = None,
        header: Optional[CSPAQ22200RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPAQ22200:
        if body is None:
            body = CSPAQ22200InBlock1()

        request_data = CSPAQ22200Request(
            body={
                "CSPAQ22200InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPAQ22200(request_data)

    현물계좌예수금주문가능금액총평가 = cspaq22200
    현물계좌예수금주문가능금액총평가.__doc__ = "현물계좌 예수금, 주문가능금액, 증거금, 담보, 정산금 등 종합 자산현황을 조회합니다."

    @require_korean_alias
    def cspaq12300(
        self,
        body: CSPAQ12300InBlock1 = None,
        header: Optional[CSPAQ12300RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPAQ12300:
        if body is None:
            body = CSPAQ12300InBlock1()

        request_data = CSPAQ12300Request(
            body={
                "CSPAQ12300InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPAQ12300(request_data)

    현물계좌잔고내역 = cspaq12300
    현물계좌잔고내역.__doc__ = "현물계좌 종목별 잔고내역 및 BEP 단가를 조회합니다."

    @require_korean_alias
    def cspaq13700(
        self,
        body: CSPAQ13700InBlock1 = None,
        header: Optional[CSPAQ13700RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPAQ13700:
        if body is None:
            body = CSPAQ13700InBlock1()

        request_data = CSPAQ13700Request(
            body={
                "CSPAQ13700InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPAQ13700(request_data)

    현물계좌주문체결내역 = cspaq13700
    현물계좌주문체결내역.__doc__ = "현물계좌 주문체결내역을 조회합니다."

    @require_korean_alias
    def cdpcq04700(
        self,
        body: CDPCQ04700InBlock1 = None,
        header: Optional[CDPCQ04700RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCDPCQ04700:
        if body is None:
            body = CDPCQ04700InBlock1()

        request_data = CDPCQ04700Request(
            body={
                "CDPCQ04700InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCDPCQ04700(request_data)

    계좌거래내역 = cdpcq04700
    계좌거래내역.__doc__ = "계좌의 기간별 거래내역을 조회합니다."

    @require_korean_alias
    def foccq33600(
        self,
        body: FOCCQ33600InBlock1 = None,
        header: Optional[FOCCQ33600RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrFOCCQ33600:
        if body is None:
            body = FOCCQ33600InBlock1()

        request_data = FOCCQ33600Request(
            body={
                "FOCCQ33600InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrFOCCQ33600(request_data)

    계좌기간별수익률 = foccq33600
    계좌기간별수익률.__doc__ = "주식 계좌의 기간별(일별/주별/월별) 수익률 상세를 조회합니다."

    @require_korean_alias
    def cspaq12200(
        self,
        body: CSPAQ12200InBlock1 = None,
        header: Optional[CSPAQ12200RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPAQ12200:
        if body is None:
            body = CSPAQ12200InBlock1()

        request_data = CSPAQ12200Request(
            body={
                "CSPAQ12200InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPAQ12200(request_data)

    현물계좌예수금주문가능금액총평가조회 = cspaq12200
    현물계좌예수금주문가능금액총평가조회.__doc__ = "현물계좌 예수금, 주문가능금액, 증거금, 담보, 정산금 등 종합 자산현황을 조회합니다. (API용)"

    @require_korean_alias
    def cspaq00600(
        self,
        body: CSPAQ00600InBlock1,
        header: Optional[CSPAQ00600RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPAQ00600:

        request_data = CSPAQ00600Request(
            body={
                "CSPAQ00600InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPAQ00600(request_data)

    계좌별신용한도조회 = cspaq00600
    계좌별신용한도조회.__doc__ = "계좌별 신용한도 및 주문가능금액/수량을 조회합니다."

    @require_korean_alias
    def cspbq00200(
        self,
        body: CSPBQ00200InBlock1,
        header: Optional[CSPBQ00200RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrCSPBQ00200:

        request_data = CSPBQ00200Request(
            body={
                "CSPBQ00200InBlock1": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrCSPBQ00200(request_data)

    현물계좌증거금률별주문가능수량조회 = cspbq00200
    현물계좌증거금률별주문가능수량조회.__doc__ = "현물계좌 증거금률별 주문가능수량 및 주문가능금액을 조회합니다."

    @require_korean_alias
    def t0424(
        self,
        body: T0424InBlock = None,
        header: Optional[T0424RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT0424:
        if body is None:
            body = T0424InBlock()

        request_data = T0424Request(
            body={
                "t0424InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT0424(request_data)

    주식잔고2 = t0424
    주식잔고2.__doc__ = "계좌 내 보유 종목별 잔고수량, 평가금액, 손익 등을 조회합니다."

    @require_korean_alias
    def t0425(
        self,
        body: T0425InBlock = None,
        header: Optional[T0425RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT0425:
        if body is None:
            body = T0425InBlock()

        request_data = T0425Request(
            body={
                "t0425InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT0425(request_data)

    주식체결미체결 = t0425
    주식체결미체결.__doc__ = "당일 주문별 체결수량, 미체결잔량, 주문상태를 조회합니다."

    def account_tracker(
        self,
        real_client,
        refresh_interval: int = 60,
        commission_rate=None,
        tick_subscriptions: bool = True,
    ):
        from ..extension import KrStockAccountTracker

        return KrStockAccountTracker(
            accno_client=self,
            real_client=real_client,
            refresh_interval=refresh_interval,
            commission_rate=commission_rate,
            tick_subscriptions=tick_subscriptions,
        )

    계좌추적기 = account_tracker
    계좌추적기.__doc__ = "계좌 실시간 추적기를 생성합니다."


__init__ = [
    Accno,
    TrCSPAQ22200,
    TrCSPAQ12300,
    TrCSPAQ13700,
    TrCDPCQ04700,
    TrFOCCQ33600,
    TrCSPAQ12200,
    TrCSPAQ00600,
    TrCSPBQ00200,
    TrT0424,
    TrT0425,
]
