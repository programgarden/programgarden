
from decimal import Decimal
from typing import Optional, Dict
from datetime import datetime
from pydantic import BaseModel, Field


class CommissionConfig(BaseModel):
    
    commission_rates: Dict[str, Decimal] = Field(
        default_factory=lambda: {"DEFAULT": Decimal("0.0025")},
        description="통화코드별 수수료율 (예: {'USD': 0.0025, 'DEFAULT': 0.0025})"
    )
    
    tax_rates: Dict[str, Decimal] = Field(
        default_factory=lambda: {"DEFAULT": Decimal("0")},
        description="통화코드별 거래세율 (예: {'HK': 0.001, 'DEFAULT': 0})"
    )
    
    def get_commission_rate(self, currency: str) -> Decimal:
        return self.commission_rates.get(currency, self.commission_rates.get("DEFAULT", Decimal("0.0025")))
    
    def get_tax_rate(self, currency: str) -> Decimal:
        return self.tax_rates.get(currency, self.tax_rates.get("DEFAULT", Decimal("0")))


class StockTradeInput(BaseModel):
    
    ticker: str = Field(..., description="종목코드")
    
    qty: Decimal = Field(..., description="수량 (소수점 잔고 포함 가능)")
    
    buy_price: Decimal = Field(..., description="매수단가 (외화)")
    
    sell_price: Decimal = Field(..., description="매도단가 (외화)")
    
    currency: str = Field(default="USD", description="통화코드")
    
    country: str = Field(default="US", description="국가코드")
    
    exchange_rate: Optional[Decimal] = Field(default=None, description="환율 (None이면 기본값 사용)")
    
    fee_rate: Optional[Decimal] = Field(default=None, description="수수료율 (None이면 0.25%)")
    
    transaction_tax_rate: Optional[Decimal] = Field(default=None, description="거래세율")


class StockPnLResult(BaseModel):
    
    gross_profit_foreign: Decimal = Field(..., description="세전 손익 (외화)")
    
    net_profit_foreign: Decimal = Field(..., description="세후 손익 (외화)")
    
    net_profit_krw: Decimal = Field(..., description="세후 손익 (원화)")
    
    total_fee_foreign: Decimal = Field(..., description="총 수수료+제세금 (외화)")
    
    buy_fee: Decimal = Field(..., description="매수 수수료")
    
    sell_fee: Decimal = Field(..., description="매도 수수료")
    
    sec_fee: Decimal = Field(default=Decimal("0"), description="SEC Fee (미국만)")
    
    taf_fee: Decimal = Field(default=Decimal("0"), description="TAF Fee (미국만)")
    
    transaction_tax: Decimal = Field(default=Decimal("0"), description="거래세")
    
    return_rate_percent: Decimal = Field(..., description="수익률 (%)")
    
    exchange_rate_used: Decimal = Field(..., description="적용 환율")
    
    is_safety_margin_applied: bool = Field(default=False, description="안전마진 적용 여부")


class StockPositionItem(BaseModel):
    
    symbol: str = Field(..., description="종목코드")
    
    symbol_name: str = Field(default="", description="종목명")
    
    currency_code: str = Field(default="USD", description="통화코드")
    
    quantity: Decimal = Field(default=Decimal("0"), description="보유수량 (소수점 잔고 AstkBalTpCode='20' 포함)")

    sellable_quantity: Decimal = Field(default=Decimal("0"), description="매도가능수량 (소수점 잔고 포함)")
    
    buy_price: Decimal = Field(default=Decimal("0"), description="매입단가")
    
    current_price: Decimal = Field(default=Decimal("0"), description="현재가")
    
    buy_amount: Decimal = Field(default=Decimal("0"), description="매입금액 (외화)")
    
    eval_amount: Decimal = Field(default=Decimal("0"), description="평가금액 (외화)")
    
    pnl_amount: Decimal = Field(default=Decimal("0"), description="평가손익 (외화)")
    
    pnl_rate: Decimal = Field(default=Decimal("0"), description="손익률 (%)")
    
    exchange_rate: Decimal = Field(default=Decimal("0"), description="기준환율")
    
    market_code: str = Field(default="", description="시장코드")
    
    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")
    
    realtime_pnl: Optional[StockPnLResult] = Field(default=None, description="실시간 손익 (수수료/세금 반영)")


class StockBalanceInfo(BaseModel):
    
    currency_code: str = Field(default="USD", description="통화코드")
    
    deposit: Decimal = Field(default=Decimal("0"), description="외화예수금")
    
    orderable_amount: Decimal = Field(default=Decimal("0"), description="주문가능금액")
    
    eval_amount: Decimal = Field(default=Decimal("0"), description="평가금액")
    
    pnl_amount: Decimal = Field(default=Decimal("0"), description="평가손익")
    
    pnl_rate: Decimal = Field(default=Decimal("0"), description="손익률 (%)")
    
    exchange_rate: Decimal = Field(default=Decimal("0"), description="기준환율")
    
    deposit_krw: Decimal = Field(default=Decimal("0"), description="원화환산 예수금")
    
    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")


class StockOpenOrder(BaseModel):
    
    order_no: str = Field(..., description="주문번호")
    
    symbol: str = Field(..., description="종목코드")
    
    symbol_name: str = Field(default="", description="종목명")
    
    order_type: str = Field(default="", description="주문유형 (01: 매도, 02: 매수)")
    
    order_qty: int | float = Field(default=0, description="주문수량 (소수점 가능)")

    order_price: Decimal = Field(default=Decimal("0"), description="주문가격")

    executed_qty: int | float = Field(default=0, description="체결수량 (소수점 가능)")

    remaining_qty: int | float = Field(default=0, description="미체결수량 (소수점 가능)")
    
    order_time: str = Field(default="", description="주문시간")
    
    order_status: str = Field(default="", description="주문상태")
    
    currency_code: str = Field(default="USD", description="통화코드")
    
    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트 시간")


class AccountPnLInfo(BaseModel):
    
    account_pnl_rate: Decimal = Field(default=Decimal("0"), description="계좌 수익률 (%)")
    total_eval_amount: Decimal = Field(default=Decimal("0"), description="총 평가금액")
    total_buy_amount: Decimal = Field(default=Decimal("0"), description="총 매입금액")
    total_pnl_amount: Decimal = Field(default=Decimal("0"), description="총 평가손익")
    position_count: int = Field(default=0, description="보유종목 수")
    currency: str = Field(default="USD", description="기준 통화")
    last_updated: Optional[datetime] = Field(default=None, description="마지막 업데이트")
