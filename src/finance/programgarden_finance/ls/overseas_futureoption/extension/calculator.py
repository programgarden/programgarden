
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from .symbol_spec_manager import SymbolSpecManager, SymbolSpec
from .models import FuturesTradeInput, FuturesPnLResult, FuturesNativePnLResult

DEFAULT_EXCHANGE_RATE = Decimal("1400")
DEFAULT_FEE_PER_CONTRACT = Decimal("7.5")
CAPITAL_GAINS_TAX_RATE = Decimal("0.11")


def compute_futures_pnl_rate(entry_price, current_price, is_long: bool) -> float:
    if entry_price is None or current_price is None:
        return 0.0
    try:
        entry = float(entry_price)
        current = float(current_price)
    except (TypeError, ValueError):
        return 0.0
    if entry <= 0:
        return 0.0
    rate = (current - entry) / entry * 100
    if not is_long:
        rate = -rate
    return rate


def calculate_futures_pnl(
    trade: FuturesTradeInput,
    spec: Optional[SymbolSpec] = None
) -> FuturesPnLResult:
    if spec is not None and spec.currency.strip().upper() != "USD":
        raise ValueError("usd_estimator_requires_usd_spec")
    if trade.manual_tick_size is not None or trade.manual_tick_value is not None:
        if trade.manual_currency.strip().upper() != "USD":
            raise ValueError("usd_estimator_requires_usd_manual_values")
    safety_margin_applied = False
    
    if trade.manual_tick_size is not None and trade.manual_tick_value is not None:
        tick_size = trade.manual_tick_size
        tick_value = trade.manual_tick_value
        decimal_places = 2
    elif spec:
        tick_size = spec.tick_size
        tick_value = spec.tick_value
        decimal_places = spec.decimal_places
    else:
        raise ValueError(
            f"Symbol spec not provided and manual_tick_size/manual_tick_value not set. "
            f"Provide either spec or manual values."
        )

    if not tick_size.is_finite() or tick_size <= 0 or not tick_value.is_finite() or tick_value <= 0:
        raise ValueError("missing_or_invalid_tick_metadata")
    
    exchange_rate = trade.exchange_rate
    if exchange_rate is None:
        exchange_rate = DEFAULT_EXCHANGE_RATE
        safety_margin_applied = True
    
    fee_per_contract = trade.custom_fee_usd
    if fee_per_contract is None:
        fee_per_contract = DEFAULT_FEE_PER_CONTRACT
        safety_margin_applied = True
    
    price_diff = trade.sell_price - trade.buy_price
    if not trade.is_long:
        price_diff = -price_diff
    
    if decimal_places > 0:
        quantize_str = "0." + "0" * decimal_places
    else:
        quantize_str = "1"
    
    total_ticks = (price_diff / tick_size).quantize(Decimal(quantize_str), ROUND_HALF_UP)
    
    qty = Decimal(str(trade.qty))
    gross_pl = total_ticks * tick_value * qty
    
    slippage_cost = Decimal("0")
    if trade.apply_slippage and safety_margin_applied:
        slippage_cost = tick_value * qty * 2
    
    total_fees = fee_per_contract * qty * 2
    
    net_pl_usd = gross_pl - total_fees - slippage_cost
    net_pl_krw = (net_pl_usd * exchange_rate).quantize(Decimal("1"), ROUND_HALF_UP)
    
    estimated_tax_krw = Decimal("0")
    if net_pl_krw > 0:
        estimated_tax_krw = (net_pl_krw * CAPITAL_GAINS_TAX_RATE).quantize(Decimal("1"), ROUND_HALF_UP)
    
    return FuturesPnLResult(
        total_ticks=total_ticks,
        gross_pl_usd=gross_pl,
        net_pl_usd=net_pl_usd,
        net_pl_krw=net_pl_krw,
        total_fees_usd=total_fees,
        slippage_cost_usd=slippage_cost,
        estimated_tax_krw=estimated_tax_krw,
        tick_size_used=tick_size,
        tick_value_used=tick_value,
        exchange_rate_used=exchange_rate,
        is_safety_margin_applied=safety_margin_applied
    )


def calculate_native_gross_pnl(
    *,
    spec: SymbolSpec,
    quantity: int,
    entry_price: Decimal,
    current_price: Decimal,
    is_long: bool = True,
) -> FuturesNativePnLResult:
    currency = spec.currency.strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("missing_or_invalid_spec_currency")
    tick_size = Decimal(str(spec.tick_size))
    tick_value = Decimal(str(spec.tick_value))
    if not tick_size.is_finite() or tick_size <= 0 or not tick_value.is_finite() or tick_value <= 0:
        raise ValueError("missing_or_invalid_tick_metadata")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
        raise ValueError("invalid_quantity")
    entry = Decimal(str(entry_price))
    current = Decimal(str(current_price))
    if not entry.is_finite() or not current.is_finite():
        raise ValueError("invalid_position_price")
    ticks = (current - entry) / tick_size
    if not is_long:
        ticks = -ticks
    return FuturesNativePnLResult(
        amount=ticks * tick_value * quantity,
        currency=currency,
        total_ticks=ticks,
        tick_size_used=tick_size,
        tick_value_used=tick_value,
    )


class FuturesPnLCalculator:
    
    def __init__(
        self,
        spec_manager: Optional[SymbolSpecManager] = None,
        default_fee_per_contract: Decimal = DEFAULT_FEE_PER_CONTRACT
    ):
        self._spec_manager = spec_manager
        self._default_fee = default_fee_per_contract
    
    @property
    def spec_manager(self) -> Optional[SymbolSpecManager]:
        return self._spec_manager
    
    def set_spec_manager(self, spec_manager: SymbolSpecManager):
        self._spec_manager = spec_manager
    
    def calculate(self, trade: FuturesTradeInput) -> FuturesPnLResult:
        spec = None
        if self._spec_manager:
            spec = self._spec_manager.get_spec(trade.symbol)
        
        return calculate_futures_pnl(trade, spec)
    
    def calculate_realtime_pnl(
        self,
        symbol: str,
        quantity: int,
        entry_price: Decimal,
        current_price: Decimal,
        is_long: bool = True,
        exchange_rate: Optional[Decimal] = None,
        custom_fee_usd: Optional[Decimal] = None
    ) -> FuturesPnLResult:
        spec = None
        manual_tick_size = None
        manual_tick_value = None
        
        if self._spec_manager:
            spec = self._spec_manager.get_spec(symbol)
        
        if not spec:
            raise ValueError(
                f"Symbol '{symbol}' not found in spec_manager. "
                f"Initialize spec_manager first or provide manual_tick_size/manual_tick_value."
            )
        
        trade = FuturesTradeInput(
            symbol=symbol,
            buy_price=entry_price if is_long else current_price,
            sell_price=current_price if is_long else entry_price,
            qty=quantity,
            is_long=is_long,
            custom_fee_usd=custom_fee_usd or self._default_fee,
            exchange_rate=exchange_rate,
            apply_slippage=False
        )
        
        return calculate_futures_pnl(trade, spec)
    
    def get_symbol_spec(self, symbol: str) -> Optional[SymbolSpec]:
        if self._spec_manager:
            return self._spec_manager.get_spec(symbol)
        return None
