
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from .models import KrStockTradeInput, KrStockPnLResult, KrCommissionConfig

DEFAULT_COMMISSION_RATE = Decimal("0.00015")

KOSPI_TAX_RATE = Decimal("0.0003")
KOSPI_RURAL_TAX_RATE = Decimal("0.0015")
KOSDAQ_TAX_RATE = Decimal("0.0018")
KOSDAQ_RURAL_TAX_RATE = Decimal("0")


def _is_kospi(market: str) -> bool:
    return market in ("1", "10", "KOSPI")


def calculate_kr_stock_pnl(
    trade: KrStockTradeInput,
    commission_config: Optional[KrCommissionConfig] = None
) -> KrStockPnLResult:
    if commission_config is None:
        commission_config = KrCommissionConfig()

    fee_rate = trade.fee_rate if trade.fee_rate is not None else commission_config.commission_rate

    buy_amount = trade.buy_price * trade.qty
    sell_amount = trade.sell_price * trade.qty

    buy_fee = int((Decimal(str(buy_amount)) * fee_rate).quantize(Decimal("1"), ROUND_HALF_UP))
    sell_fee = int((Decimal(str(sell_amount)) * fee_rate).quantize(Decimal("1"), ROUND_HALF_UP))

    if _is_kospi(trade.market):
        tax_rate = commission_config.kospi_tax_rate
        rural_rate = commission_config.kospi_rural_tax_rate
    else:
        tax_rate = commission_config.kosdaq_tax_rate
        rural_rate = commission_config.kosdaq_rural_tax_rate

    transaction_tax = int((Decimal(str(sell_amount)) * tax_rate).quantize(Decimal("1"), ROUND_HALF_UP))
    rural_tax = int((Decimal(str(sell_amount)) * rural_rate).quantize(Decimal("1"), ROUND_HALF_UP))

    gross_profit = sell_amount - buy_amount
    total_fee = buy_fee + sell_fee + transaction_tax + rural_tax
    net_profit = gross_profit - total_fee

    total_cost = buy_amount + buy_fee
    if total_cost > 0:
        return_rate = (Decimal(str(net_profit)) / Decimal(str(total_cost)) * 100).quantize(
            Decimal("0.01"), ROUND_HALF_UP
        )
    else:
        return_rate = Decimal("0")

    return KrStockPnLResult(
        gross_profit=gross_profit,
        net_profit=net_profit,
        total_fee=total_fee,
        buy_fee=buy_fee,
        sell_fee=sell_fee,
        transaction_tax=transaction_tax,
        rural_tax=rural_tax,
        return_rate_percent=return_rate,
        market=trade.market,
    )


class KrStockPnLCalculator:

    def __init__(self, commission_config: Optional[KrCommissionConfig] = None):
        self._config = commission_config or KrCommissionConfig()

    @property
    def commission_config(self) -> KrCommissionConfig:
        return self._config

    def update_config(self, commission_config: KrCommissionConfig):
        self._config = commission_config

    def calculate(self, trade: KrStockTradeInput) -> KrStockPnLResult:
        return calculate_kr_stock_pnl(trade, self._config)

    def calculate_realtime_pnl(
        self,
        symbol: str,
        quantity: int,
        buy_price: int,
        current_price: int,
        market: str = "KOSPI",
    ) -> KrStockPnLResult:
        trade = KrStockTradeInput(
            ticker=symbol,
            qty=quantity,
            buy_price=buy_price,
            sell_price=current_price,
            market=market,
            fee_rate=self._config.commission_rate,
        )
        return calculate_kr_stock_pnl(trade, self._config)
