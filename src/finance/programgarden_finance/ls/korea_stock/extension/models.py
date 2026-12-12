
from decimal import Decimal
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class KrCommissionConfig(BaseModel):

    commission_rate: Decimal = Field(
        default=Decimal("0.00015"),
        description="수수료율 (기본 0.015%, MTS/HTS/API)"
    )

    kospi_tax_rate: Decimal = Field(
        default=Decimal("0.0003"),
        description="KOSPI 증권거래세율 (0.03%)"
    )

    kospi_rural_tax_rate: Decimal = Field(
        default=Decimal("0.0015"),
        description="KOSPI 농어촌특별세율 (0.15%)"
    )

    kosdaq_tax_rate: Decimal = Field(
        default=Decimal("0.0018"),
        description="KOSDAQ 증권거래세율 (0.18%)"
    )

    kosdaq_rural_tax_rate: Decimal = Field(
        default=Decimal("0"),
        description="KOSDAQ 농어촌특별세율 (없음)"
    )

    def get_sell_tax_rate(self, market: str) -> Decimal:
        if market in ("1", "10", "KOSPI"):
            return self.kospi_tax_rate + self.kospi_rural_tax_rate
        elif market in ("2", "20", "KOSDAQ"):
            return self.kosdaq_tax_rate + self.kosdaq_rural_tax_rate
        return self.kosdaq_tax_rate


class KrStockTradeInput(BaseModel):

    ticker: str = Field(..., description="종목코드 (6자리, 예: '005930')")

    qty: int = Field(..., description="수량")

    buy_price: int = Field(..., description="매수단가 (원)")

    sell_price: int = Field(..., description="매도단가 (원)")

    market: str = Field(default="KOSPI", description="시장구분 (KOSPI/KOSDAQ)")

    fee_rate: Optional[Decimal] = Field(default=None, description="수수료율 (None이면 0.015%)")


class KrStockPnLResult(BaseModel):

    gross_profit: int = Field(..., description="세전 손익 (원)")

    net_profit: int = Field(..., description="세후 손익 (원, 수수료+세금 차감)")

    total_fee: int = Field(..., description="총 수수료+제세금 (원)")

    buy_fee: int = Field(..., description="매수 수수료 (원)")

    sell_fee: int = Field(..., description="매도 수수료 (원)")

    transaction_tax: int = Field(default=0, description="증권거래세 (원)")

    rural_tax: int = Field(default=0, description="농어촌특별세 (원)")

    return_rate_percent: Decimal = Field(..., description="수익률 (%)")

    market: str = Field(default="KOSPI", description="시장구분")


class KrStockPositionItem(BaseModel):

    symbol: str = Field(..., description="종목코드 (6자리)")

    symbol_name: str = Field(default="", description="종목명")

    quantity: int = Field(default=0, description="보유수량")

    sellable_quantity: int = Field(default=0, description="매도가능수량")

    buy_price: int = Field(default=0, description="매입단가 (원)")

    current_price: int = Field(default=0, description="현재가 (원)")

    buy_amount: int = Field(default=0, description="매입금액 (원)")

    eval_amount: int = Field(default=0, description="평가금액 (원)")

    pnl_amount: int = Field(default=0, description="평가손익 (원)")

    pnl_rate: float = Field(default=0.0, description="손익률 (%)")

    market: str = Field(default="", description="시장구분 (1:KOSPI, 2:KOSDAQ)")

    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")

    realtime_pnl: Optional[KrStockPnLResult] = Field(default=None, description="실시간 손익 (수수료/세금 반영)")


class KrStockBalanceInfo(BaseModel):

    deposit: int = Field(default=0, description="예수금 (원)")

    d1_deposit: int = Field(default=0, description="D1예수금 (원)")

    d2_deposit: int = Field(default=0, description="D2예수금 (원)")

    orderable_amount: int = Field(default=0, description="현금주문가능금액 (원)")

    substitute_amount: int = Field(default=0, description="대용금액 (원)")

    margin_cash: int = Field(default=0, description="증거금현금 (원)")

    receivable_amount: int = Field(default=0, description="미수금액 (원)")

    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")


class KrStockOpenOrder(BaseModel):

    order_no: int = Field(..., description="주문번호")

    symbol: str = Field(..., description="종목코드")

    order_type: str = Field(default="", description="매매구분 (매도/매수)")

    order_qty: int = Field(default=0, description="주문수량")

    order_price: int = Field(default=0, description="주문가격 (원)")

    executed_qty: int = Field(default=0, description="체결수량")

    executed_price: int = Field(default=0, description="체결가격 (원)")

    remaining_qty: int = Field(default=0, description="미체결잔량")

    order_time: str = Field(default="", description="주문시간")

    order_status: str = Field(default="", description="주문상태")

    order_method: str = Field(default="", description="호가유형")

    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")


class KrAccountPnLInfo(BaseModel):

    account_pnl_rate: Decimal = Field(default=Decimal("0"), description="계좌 수익률 (%)")
    total_eval_amount: int = Field(default=0, description="총 평가금액 (원)")
    total_buy_amount: int = Field(default=0, description="총 매입금액 (원)")
    total_pnl_amount: int = Field(default=0, description="총 평가손익 (원)")
    realized_pnl: int = Field(default=0, description="실현손익 (원)")
    estimated_asset: int = Field(default=0, description="추정순자산 (원)")
    position_count: int = Field(default=0, description="보유종목 수")
    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트")
