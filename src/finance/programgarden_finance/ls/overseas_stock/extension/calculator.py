
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Optional

from .models import StockTradeInput, StockPnLResult, CommissionConfig

DEFAULT_EXCHANGE_RATE = Decimal("1400")
DEFAULT_FEE_RATE = Decimal("0.0025")

SEC_FEE_RATE = Decimal("0.000008")
TAF_FEE_PER_SHARE = Decimal("0.000166")

COUNTRY_TAX_RATES: Dict[str, Decimal] = {
    "US": Decimal("0"),
    "HK": Decimal("0.001"),
    "CN": Decimal("0.001"),
    "JP": Decimal("0"),
    "DEFAULT": Decimal("0.001")
}

CURRENCY_TO_COUNTRY: Dict[str, str] = {
    "USD": "US",
    "HKD": "HK",
    "CNY": "CN",
    "JPY": "JP",
    "EUR": "EU",
    "GBP": "GB",
}


def get_country_from_currency(currency: str) -> str:
    return CURRENCY_TO_COUNTRY.get(currency, "US")


def calculate_stock_pnl(
    trade: StockTradeInput,
    commission_config: Optional[CommissionConfig] = None
) -> StockPnLResult:
    safety_margin_applied = False
    
    if commission_config is None:
        commission_config = CommissionConfig()
    
    exchange_rate = trade.exchange_rate
    if exchange_rate is None:
        exchange_rate = DEFAULT_EXCHANGE_RATE
        safety_margin_applied = True
    
    fee_rate = trade.fee_rate
    if fee_rate is None:
        fee_rate = commission_config.get_commission_rate(trade.currency)
        if fee_rate == DEFAULT_FEE_RATE:
            safety_margin_applied = True
    
    qty = Decimal(str(trade.qty))
    buy_price = trade.buy_price
    sell_price = trade.sell_price
    
    buy_amount = buy_price * qty
    sell_amount = sell_price * qty
    
    buy_fee = (buy_amount * fee_rate).quantize(Decimal("0.01"), ROUND_HALF_UP)
    sell_fee = (sell_amount * fee_rate).quantize(Decimal("0.01"), ROUND_HALF_UP)
    
    sec_fee = Decimal("0")
    taf_fee = Decimal("0")
    country = trade.country or get_country_from_currency(trade.currency)
    
    if country == "US":
        sec_fee = (sell_amount * SEC_FEE_RATE).quantize(Decimal("0.01"), ROUND_HALF_UP)
        
        taf_fee = (TAF_FEE_PER_SHARE * qty).quantize(Decimal("0.01"), ROUND_HALF_UP)
        taf_fee = max(Decimal("0.01"), min(taf_fee, Decimal("8.30")))
    
    tax_rate = trade.transaction_tax_rate
    if tax_rate is None:
        tax_rate = commission_config.get_tax_rate(trade.currency)
        if tax_rate is None or tax_rate == Decimal("0"):
            tax_rate = COUNTRY_TAX_RATES.get(country, COUNTRY_TAX_RATES["DEFAULT"])
        if tax_rate > 0:
            safety_margin_applied = True
    
    transaction_tax = (sell_amount * tax_rate).quantize(Decimal("0.01"), ROUND_HALF_UP)
    
    gross_profit = sell_amount - buy_amount
    total_fees = buy_fee + sell_fee + sec_fee + taf_fee + transaction_tax
    net_profit_foreign = gross_profit - total_fees
    net_profit_krw = (net_profit_foreign * exchange_rate).quantize(Decimal("1"), ROUND_HALF_UP)
    
    total_cost = buy_amount + buy_fee
    if total_cost > 0:
        return_rate = ((net_profit_foreign / total_cost) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    else:
        return_rate = Decimal("0")
    
    return StockPnLResult(
        gross_profit_foreign=gross_profit,
        net_profit_foreign=net_profit_foreign,
        net_profit_krw=net_profit_krw,
        total_fee_foreign=total_fees,
        buy_fee=buy_fee,
        sell_fee=sell_fee,
        sec_fee=sec_fee,
        taf_fee=taf_fee,
        transaction_tax=transaction_tax,
        return_rate_percent=return_rate,
        exchange_rate_used=exchange_rate,
        is_safety_margin_applied=safety_margin_applied
    )


class StockPnLCalculator:
    
    def __init__(self, commission_config: Optional[CommissionConfig] = None):
        self._config = commission_config or CommissionConfig()
    
    @property
    def commission_config(self) -> CommissionConfig:
        return self._config
    
    def update_config(self, commission_config: CommissionConfig):
        self._config = commission_config
    
    def calculate(self, trade: StockTradeInput) -> StockPnLResult:
        return calculate_stock_pnl(trade, self._config)
    
    def calculate_realtime_pnl(
        self,
        symbol: str,
        quantity: Decimal,
        buy_price: Decimal,
        current_price: Decimal,
        currency: str = "USD",
        exchange_rate: Optional[Decimal] = None
    ) -> StockPnLResult:
        trade = StockTradeInput(
            ticker=symbol,
            qty=quantity,
            buy_price=buy_price,
            sell_price=current_price,
            currency=currency,
            country=get_country_from_currency(currency),
            exchange_rate=exchange_rate,
            fee_rate=self._config.get_commission_rate(currency),
            transaction_tax_rate=self._config.get_tax_rate(currency),
        )
        return calculate_stock_pnl(trade, self._config)
