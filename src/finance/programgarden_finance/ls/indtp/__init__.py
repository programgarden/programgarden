
from typing import Optional
from programgarden_finance.ls.tr_base import set_tr_header_options
from programgarden_finance.ls.models import SetupOptions
from programgarden_finance.ls.token_manager import TokenManager
from . import t1511
from .t1511 import TrT1511
from .t1511.blocks import T1511InBlock, T1511Request, T1511RequestHeader
from . import t1514
from .t1514 import TrT1514
from .t1514.blocks import T1514InBlock, T1514Request, T1514RequestHeader
from . import t1516
from .t1516 import TrT1516
from .t1516.blocks import T1516InBlock, T1516Request, T1516RequestHeader
from . import t8408
from .t8408 import TrT8408
from .t8408.blocks import T8408InBlock, T8408Request, T8408RequestHeader
from . import t8409
from .t8409 import TrT8409
from .t8409.blocks import T8409InBlock, T8409Request, T8409RequestHeader

from programgarden_core.korea_alias import require_korean_alias


class Indtp:

    def __init__(self, token_manager: TokenManager):
        if not token_manager:
            raise ValueError("token_manager is required")
        self.token_manager = token_manager

    @require_korean_alias
    def t1511(
        self,
        body: T1511InBlock,
        header: Optional[T1511RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1511:

        request_data = T1511Request(
            body={
                "t1511InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1511(request_data)

    업종현재가 = t1511
    업종현재가.__doc__ = "업종코드로 업종 지수, 등락률, 거래량, 52주 고저가를 조회합니다."

    @require_korean_alias
    def t1514(
        self,
        body: T1514InBlock,
        header: Optional[T1514RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1514:

        request_data = T1514Request(
            body={
                "t1514InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1514(request_data)

    업종기간별추이 = t1514
    업종기간별추이.__doc__ = "업종코드로 업종 지수의 기간별(일/주/월) 추이(OHLC·등락률·거래량·시장폭·외인기관순매수)를 조회합니다."

    @require_korean_alias
    def t1516(
        self,
        body: T1516InBlock,
        header: Optional[T1516RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT1516:

        request_data = T1516Request(
            body={
                "t1516InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT1516(request_data)

    업종별종목시세 = t1516
    업종별종목시세.__doc__ = "업종코드로 해당 업종의 종목별 시세(현재가, 등락률, PER 등)를 조회합니다."

    @require_korean_alias
    def t8408(
        self,
        body: T8408InBlock,
        header: Optional[T8408RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT8408:

        request_data = T8408Request(
            body={
                "t8408InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT8408(request_data)

    업종차트틱 = t8408
    업종차트틱.__doc__ = "업종코드로 업종 지수의 틱/N틱 차트(지수 OHLC·거래량)를 조회합니다."

    @require_korean_alias
    def t8409(
        self,
        body: T8409InBlock,
        header: Optional[T8409RequestHeader] = None,
        options: Optional[SetupOptions] = None,
    ) -> TrT8409:

        request_data = T8409Request(
            body={
                "t8409InBlock": body
            },
        )
        set_tr_header_options(
            token_manager=self.token_manager,
            header=header,
            options=options,
            request_data=request_data
        )

        return TrT8409(request_data)

    업종차트분 = t8409
    업종차트분.__doc__ = "업종코드로 업종 지수의 N분(0=30초) 차트(지수 OHLC·거래량·거래대금)를 조회합니다."


__all__ = [
    Indtp,
    t1511,
    t1514,
    t1516,
    t8408,
    t8409,
]
