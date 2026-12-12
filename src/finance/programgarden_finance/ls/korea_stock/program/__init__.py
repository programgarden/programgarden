
from typing import Optional

from programgarden_core.korea_alias import require_korean_alias
from programgarden_finance.ls.tr_base import set_tr_header_options
from programgarden_finance.ls.models import SetupOptions
from programgarden_finance.ls.token_manager import TokenManager

from . import t1631, t1632, t1633, t1636, t1637, t1640, t1662
from .t1631 import TrT1631
from .t1631.blocks import T1631InBlock, T1631Request, T1631RequestHeader
from .t1632 import TrT1632
from .t1632.blocks import T1632InBlock, T1632Request, T1632RequestHeader
from .t1633 import TrT1633
from .t1633.blocks import T1633InBlock, T1633Request, T1633RequestHeader
from .t1636 import TrT1636
from .t1636.blocks import T1636InBlock, T1636Request, T1636RequestHeader
from .t1637 import TrT1637
from .t1637.blocks import T1637InBlock, T1637Request, T1637RequestHeader
from .t1640 import TrT1640
from .t1640.blocks import T1640InBlock, T1640Request, T1640RequestHeader
from .t1662 import TrT1662
from .t1662.blocks import T1662InBlock, T1662Request, T1662RequestHeader


class Program:

    def __init__(self, token_manager: TokenManager):
        if not token_manager:
            raise ValueError("token_manager is required")
        self.token_manager = token_manager

    @require_korean_alias
    def t1631(
        self,
        body: T1631InBlock,
        header: Optional[T1631RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1631:

        request_data = T1631Request(
            body={
                "t1631InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1631(request_data)

    프로그램매매종합조회 = t1631
    프로그램매매종합조회.__doc__ = (
        "Query Korean stock program trading (eight scalar order/remainder "
        "aggregates plus a program trading row array)."
    )

    @require_korean_alias
    def t1632(
        self,
        body: T1632InBlock,
        header: Optional[T1632RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1632:

        request_data = T1632Request(
            body={
                "t1632InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1632(request_data)

    시간대별프로그램매매추이 = t1632
    시간대별프로그램매매추이.__doc__ = (
        "Query time-bucketed KP200/BASIS and program-trading flow (total / "
        "arbitrage / non-arbitrage) per time bucket for KOSPI or KOSDAQ. "
        "Supports tr_cont auto-paging via occurs_req()."
    )

    @require_korean_alias
    def t1633(
        self,
        body: T1633InBlock,
        header: Optional[T1633RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1633:

        request_data = T1633Request(
            body={
                "t1633InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1633(request_data)

    기간별프로그램매매추이 = t1633
    기간별프로그램매매추이.__doc__ = (
        "Query period-based (daily / weekly / monthly) program-trading flow "
        "on KOSPI / KOSDAQ over an [fdate, tdate] period. Supports tr_cont "
        "auto-paging via occurs_req() with a single date cursor."
    )

    @require_korean_alias
    def t1636(
        self,
        body: T1636InBlock,
        header: Optional[T1636RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1636:

        request_data = T1636Request(
            body={
                "t1636InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1636(request_data)

    종목별프로그램매매동향 = t1636
    종목별프로그램매매동향.__doc__ = (
        "Query Korean stock program trading flow by symbol on KOSPI / KOSDAQ "
        "(includes the net-buy ratio versus market cap added by LS on 2026-01-08)."
    )

    @require_korean_alias
    def t1637(
        self,
        body: T1637InBlock,
        header: Optional[T1637RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1637:

        request_data = T1637Request(
            body={
                "t1637InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1637(request_data)

    종목별프로그램매매추이 = t1637
    종목별프로그램매매추이.__doc__ = (
        "Query per-symbol program-trading time series (price, change, buy / sell / "
        "net-buy amount and quantity) bucketed by time or day. Supports tr_cont "
        "auto-paging via occurs_req() with a gubun2-aware cursor."
    )

    @require_korean_alias
    def t1640(
        self,
        body: T1640InBlock,
        header: Optional[T1640RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1640:

        request_data = T1640Request(
            body={
                "t1640InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1640(request_data)

    프로그램매매종합조회미니 = t1640
    프로그램매매종합조회미니.__doc__ = (
        "Query Korean stock program-trading mini snapshot — single object with "
        "buy / sell / net-buy quantity, amount, day-over-day changes, and basis "
        "for one market + arbitrage combination."
    )

    @require_korean_alias
    def t1662(
        self,
        body: T1662InBlock,
        header: Optional[T1662RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1662:

        request_data = T1662Request(
            body={
                "t1662InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1662(request_data)

    시간대별프로그램매매추이차트 = t1662
    시간대별프로그램매매추이차트.__doc__ = (
        "Query time-chart program-trading flow (KP200 / BASIS / change-sign / "
        "total / arbitrage / non-arbitrage buy / sell / net-buy / volume) per time "
        "bucket on KOSPI or KOSDAQ. Single response — no continuation paging."
    )


__all__ = [
    Program,
    t1631,
    t1632,
    t1633,
    t1636,
    t1637,
    t1640,
    t1662,
]
