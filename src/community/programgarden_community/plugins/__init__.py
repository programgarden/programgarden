
from typing import Optional, Dict, Any


def register_all_plugins() -> None:
    from programgarden_core.registry import PluginRegistry

    registry = PluginRegistry()

    from .rsi import RSI_SCHEMA, rsi_condition
    from .macd import MACD_SCHEMA, macd_condition
    from .bollinger_bands import BOLLINGER_SCHEMA, bollinger_condition
    from .volume_spike import VOLUME_SPIKE_SCHEMA, volume_spike_condition
    from .ma_cross import MA_CROSS_SCHEMA, ma_cross_condition
    from .dual_momentum import DUAL_MOMENTUM_SCHEMA, dual_momentum_condition
    from .stochastic import STOCHASTIC_SCHEMA, stochastic_condition
    from .atr import ATR_SCHEMA, atr_condition
    from .price_channel import PRICE_CHANNEL_SCHEMA, price_channel_condition
    from .price_change import PRICE_CHANGE_SCHEMA, price_change_condition
    from .price_level import PRICE_LEVEL_SCHEMA, price_level_condition
    from .adx import ADX_SCHEMA, adx_condition
    from .obv import OBV_SCHEMA, obv_condition
    from .golden_ratio import GOLDEN_RATIO_SCHEMA, golden_ratio_condition
    from .pivot_point import PIVOT_POINT_SCHEMA, pivot_point_condition
    from .mean_reversion import MEAN_REVERSION_SCHEMA, mean_reversion_condition
    from .breakout_retest import BREAKOUT_RETEST_SCHEMA, breakout_retest_condition
    from .three_line_strike import THREE_LINE_STRIKE_SCHEMA, three_line_strike_condition
    from .ichimoku_cloud import ICHIMOKU_CLOUD_SCHEMA, ichimoku_cloud_condition
    from .vwap import VWAP_SCHEMA, vwap_condition
    from .parabolic_sar import PARABOLIC_SAR_SCHEMA, parabolic_sar_condition
    from .williams_r import WILLIAMS_R_SCHEMA, williams_r_condition
    from .cci import CCI_SCHEMA, cci_condition
    from .supertrend import SUPERTREND_SCHEMA, supertrend_condition
    from .keltner_channel import KELTNER_CHANNEL_SCHEMA, keltner_channel_condition
    from .trix import TRIX_SCHEMA, trix_condition
    from .cmf import CMF_SCHEMA, cmf_condition
    from .engulfing import ENGULFING_SCHEMA, engulfing_condition
    from .hammer_shooting_star import HAMMER_SHOOTING_STAR_SCHEMA, hammer_shooting_star_condition
    from .doji import DOJI_SCHEMA, doji_condition
    from .morning_evening_star import MORNING_EVENING_STAR_SCHEMA, morning_evening_star_condition
    from .regime_detection import REGIME_DETECTION_SCHEMA, regime_detection_condition
    from .relative_strength import RELATIVE_STRENGTH_SCHEMA, relative_strength_condition
    from .multi_timeframe_confirmation import MTF_CONFIRMATION_SCHEMA, multi_timeframe_confirmation_condition
    from .correlation_analysis import CORRELATION_ANALYSIS_SCHEMA, correlation_analysis_condition
    from .contango_backwardation import CONTANGO_BACKWARDATION_SCHEMA, contango_backwardation_condition
    from .calendar_spread import CALENDAR_SPREAD_SCHEMA, calendar_spread_condition
    from .z_score import Z_SCORE_SCHEMA, z_score_condition
    from .squeeze_momentum import SQUEEZE_MOMENTUM_SCHEMA, squeeze_momentum_condition
    from .momentum_rank import MOMENTUM_RANK_SCHEMA, momentum_rank_condition
    from .market_internals import MARKET_INTERNALS_SCHEMA, market_internals_condition
    from .pair_trading import PAIR_TRADING_SCHEMA, pair_trading_condition
    from .time_series_momentum import TSMOM_SCHEMA, time_series_momentum_condition
    from .connors_rsi import CONNORS_RSI_SCHEMA, connors_rsi_condition
    from .mfi import MFI_SCHEMA, mfi_condition
    from .coppock_curve import COPPOCK_CURVE_SCHEMA, coppock_curve_condition
    from .elder_ray import ELDER_RAY_SCHEMA, elder_ray_condition
    from .turtle_breakout import TURTLE_BREAKOUT_SCHEMA, turtle_breakout_condition
    from .volatility_breakout import VOLATILITY_BREAKOUT_SCHEMA, volatility_breakout_condition
    from .seasonal_filter import SEASONAL_FILTER_SCHEMA, seasonal_filter_condition
    from .tactical_asset_allocation import TAA_SCHEMA, taa_condition
    from .magic_formula import MAGIC_FORMULA_SCHEMA, magic_formula_condition
    from .support_resistance_levels import SUPPORT_RESISTANCE_LEVELS_SCHEMA, support_resistance_levels_condition
    from .level_touch import LEVEL_TOUCH_SCHEMA, level_touch_condition
    from .rsi_divergence import RSI_DIVERGENCE_SCHEMA, rsi_divergence_condition
    from .ultimate_oscillator import ULTIMATE_OSCILLATOR_SCHEMA, ultimate_oscillator_condition
    from .kdj import KDJ_SCHEMA, kdj_condition
    from .aroon import AROON_SCHEMA, aroon_condition
    from .heikin_ashi import HEIKIN_ASHI_SCHEMA, heikin_ashi_condition
    from .vortex_indicator import VORTEX_INDICATOR_SCHEMA, vortex_indicator_condition
    from .hurst_exponent import HURST_EXPONENT_SCHEMA, hurst_exponent_condition

    from .fisher_transform import FISHER_TRANSFORM_SCHEMA, fisher_transform_condition
    from .cmo import CMO_SCHEMA, cmo_condition
    from .schaff_trend_cycle import SCHAFF_TREND_CYCLE_SCHEMA, schaff_trend_cycle_condition
    from .qqe import QQE_SCHEMA, qqe_condition
    from .piotroski_f_score import PIOTROSKI_SCHEMA, piotroski_f_score_condition
    from .graham_number import GRAHAM_SCHEMA, graham_number_condition
    from .dcf_fair_value import DCF_SCHEMA, dcf_fair_value_condition
    from .ev_ebitda_screen import EV_EBITDA_SCHEMA, ev_ebitda_screen_condition

    from .stop_loss import STOP_LOSS_SCHEMA, stop_loss_condition
    from .profit_target import PROFIT_TARGET_SCHEMA, profit_target_condition
    from .trailing_stop import TRAILING_STOP_SCHEMA, trailing_stop_condition
    from .partial_take_profit import PARTIAL_TAKE_PROFIT_SCHEMA, partial_take_profit_condition
    from .time_based_exit import TIME_BASED_EXIT_SCHEMA, time_based_exit_condition
    from .drawdown_protection import DRAWDOWN_PROTECTION_SCHEMA, drawdown_protection_condition
    from .volatility_position_sizing import VOLATILITY_POSITION_SIZING_SCHEMA, volatility_position_sizing_condition
    from .roll_management import ROLL_MANAGEMENT_SCHEMA, roll_management_condition
    from .kelly_criterion import KELLY_CRITERION_SCHEMA, kelly_criterion_condition
    from .risk_parity import RISK_PARITY_SCHEMA, risk_parity_condition
    from .var_cvar_monitor import VAR_CVAR_MONITOR_SCHEMA, var_cvar_monitor_condition
    from .correlation_guard import CORRELATION_GUARD_SCHEMA, correlation_guard_condition
    from .beta_hedge import BETA_HEDGE_SCHEMA, beta_hedge_condition
    from .dynamic_stop_loss import DYNAMIC_STOP_LOSS_SCHEMA, dynamic_stop_loss_condition
    from .max_position_limit import MAX_POSITION_LIMIT_SCHEMA, max_position_limit_condition
    from .sharpe_ratio_monitor import SHARPE_RATIO_MONITOR_SCHEMA, sharpe_ratio_monitor_condition
    from .sortino_ratio import SORTINO_RATIO_SCHEMA, sortino_ratio_condition
    from .calmar_ratio import CALMAR_RATIO_SCHEMA, calmar_ratio_condition
    from .portfolio_optimizer import PORTFOLIO_OPTIMIZER_SCHEMA, portfolio_optimizer_condition

    technical_plugins = [
        ("RSI", rsi_condition, RSI_SCHEMA),
        ("MACD", macd_condition, MACD_SCHEMA),
        ("BollingerBands", bollinger_condition, BOLLINGER_SCHEMA),
        ("VolumeSpike", volume_spike_condition, VOLUME_SPIKE_SCHEMA),
        ("MovingAverageCross", ma_cross_condition, MA_CROSS_SCHEMA),
        ("DualMomentum", dual_momentum_condition, DUAL_MOMENTUM_SCHEMA),
        ("Stochastic", stochastic_condition, STOCHASTIC_SCHEMA),
        ("ATR", atr_condition, ATR_SCHEMA),
        ("PriceChannel", price_channel_condition, PRICE_CHANNEL_SCHEMA),
        ("ADX", adx_condition, ADX_SCHEMA),
        ("OBV", obv_condition, OBV_SCHEMA),
        ("GoldenRatio", golden_ratio_condition, GOLDEN_RATIO_SCHEMA),
        ("PivotPoint", pivot_point_condition, PIVOT_POINT_SCHEMA),
        ("MeanReversion", mean_reversion_condition, MEAN_REVERSION_SCHEMA),
        ("BreakoutRetest", breakout_retest_condition, BREAKOUT_RETEST_SCHEMA),
        ("ThreeLineStrike", three_line_strike_condition, THREE_LINE_STRIKE_SCHEMA),
        ("IchimokuCloud", ichimoku_cloud_condition, ICHIMOKU_CLOUD_SCHEMA),
        ("VWAP", vwap_condition, VWAP_SCHEMA),
        ("ParabolicSAR", parabolic_sar_condition, PARABOLIC_SAR_SCHEMA),
        ("WilliamsR", williams_r_condition, WILLIAMS_R_SCHEMA),
        ("CCI", cci_condition, CCI_SCHEMA),
        ("Supertrend", supertrend_condition, SUPERTREND_SCHEMA),
        ("KeltnerChannel", keltner_channel_condition, KELTNER_CHANNEL_SCHEMA),
        ("TRIX", trix_condition, TRIX_SCHEMA),
        ("CMF", cmf_condition, CMF_SCHEMA),
        ("Engulfing", engulfing_condition, ENGULFING_SCHEMA),
        ("HammerShootingStar", hammer_shooting_star_condition, HAMMER_SHOOTING_STAR_SCHEMA),
        ("Doji", doji_condition, DOJI_SCHEMA),
        ("MorningEveningStar", morning_evening_star_condition, MORNING_EVENING_STAR_SCHEMA),
        ("RegimeDetection", regime_detection_condition, REGIME_DETECTION_SCHEMA),
        ("RelativeStrength", relative_strength_condition, RELATIVE_STRENGTH_SCHEMA),
        ("MultiTimeframeConfirmation", multi_timeframe_confirmation_condition, MTF_CONFIRMATION_SCHEMA),
        ("CorrelationAnalysis", correlation_analysis_condition, CORRELATION_ANALYSIS_SCHEMA),
        ("ContangoBackwardation", contango_backwardation_condition, CONTANGO_BACKWARDATION_SCHEMA),
        ("CalendarSpread", calendar_spread_condition, CALENDAR_SPREAD_SCHEMA),
        ("ZScore", z_score_condition, Z_SCORE_SCHEMA),
        ("SqueezeMomentum", squeeze_momentum_condition, SQUEEZE_MOMENTUM_SCHEMA),
        ("MomentumRank", momentum_rank_condition, MOMENTUM_RANK_SCHEMA),
        ("MarketInternals", market_internals_condition, MARKET_INTERNALS_SCHEMA),
        ("PairTrading", pair_trading_condition, PAIR_TRADING_SCHEMA),
        ("TimeSeriesMomentum", time_series_momentum_condition, TSMOM_SCHEMA),
        ("ConnorsRSI", connors_rsi_condition, CONNORS_RSI_SCHEMA),
        ("MFI", mfi_condition, MFI_SCHEMA),
        ("CoppockCurve", coppock_curve_condition, COPPOCK_CURVE_SCHEMA),
        ("ElderRay", elder_ray_condition, ELDER_RAY_SCHEMA),
        ("TurtleBreakout", turtle_breakout_condition, TURTLE_BREAKOUT_SCHEMA),
        ("VolatilityBreakout", volatility_breakout_condition, VOLATILITY_BREAKOUT_SCHEMA),
        ("SeasonalFilter", seasonal_filter_condition, SEASONAL_FILTER_SCHEMA),
        ("TacticalAssetAllocation", taa_condition, TAA_SCHEMA),
        ("MagicFormula", magic_formula_condition, MAGIC_FORMULA_SCHEMA),
        ("SupportResistanceLevels", support_resistance_levels_condition, SUPPORT_RESISTANCE_LEVELS_SCHEMA),
        ("LevelTouch", level_touch_condition, LEVEL_TOUCH_SCHEMA),
        ("RSIDivergence", rsi_divergence_condition, RSI_DIVERGENCE_SCHEMA),
        ("UltimateOscillator", ultimate_oscillator_condition, ULTIMATE_OSCILLATOR_SCHEMA),
        ("KDJ", kdj_condition, KDJ_SCHEMA),
        ("Aroon", aroon_condition, AROON_SCHEMA),
        ("HeikinAshi", heikin_ashi_condition, HEIKIN_ASHI_SCHEMA),
        ("VortexIndicator", vortex_indicator_condition, VORTEX_INDICATOR_SCHEMA),
        ("HurstExponent", hurst_exponent_condition, HURST_EXPONENT_SCHEMA),
        ("FisherTransform", fisher_transform_condition, FISHER_TRANSFORM_SCHEMA),
        ("CMO", cmo_condition, CMO_SCHEMA),
        ("SchaffTrendCycle", schaff_trend_cycle_condition, SCHAFF_TREND_CYCLE_SCHEMA),
        ("QQE", qqe_condition, QQE_SCHEMA),
        ("PiotroskiFScore", piotroski_f_score_condition, PIOTROSKI_SCHEMA),
        ("GrahamNumber", graham_number_condition, GRAHAM_SCHEMA),
        ("DCFFairValue", dcf_fair_value_condition, DCF_SCHEMA),
        ("EVEBITDAScreen", ev_ebitda_screen_condition, EV_EBITDA_SCHEMA),
        ("PriceChange", price_change_condition, PRICE_CHANGE_SCHEMA),
        ("PriceLevel", price_level_condition, PRICE_LEVEL_SCHEMA),
    ]

    position_plugins = [
        ("StopLoss", stop_loss_condition, STOP_LOSS_SCHEMA),
        ("ProfitTarget", profit_target_condition, PROFIT_TARGET_SCHEMA),
        ("TrailingStop", trailing_stop_condition, TRAILING_STOP_SCHEMA),
        ("PartialTakeProfit", partial_take_profit_condition, PARTIAL_TAKE_PROFIT_SCHEMA),
        ("TimeBasedExit", time_based_exit_condition, TIME_BASED_EXIT_SCHEMA),
        ("DrawdownProtection", drawdown_protection_condition, DRAWDOWN_PROTECTION_SCHEMA),
        ("VolatilityPositionSizing", volatility_position_sizing_condition, VOLATILITY_POSITION_SIZING_SCHEMA),
        ("RollManagement", roll_management_condition, ROLL_MANAGEMENT_SCHEMA),
        ("KellyCriterion", kelly_criterion_condition, KELLY_CRITERION_SCHEMA),
        ("RiskParity", risk_parity_condition, RISK_PARITY_SCHEMA),
        ("VarCvarMonitor", var_cvar_monitor_condition, VAR_CVAR_MONITOR_SCHEMA),
        ("CorrelationGuard", correlation_guard_condition, CORRELATION_GUARD_SCHEMA),
        ("BetaHedge", beta_hedge_condition, BETA_HEDGE_SCHEMA),
        ("DynamicStopLoss", dynamic_stop_loss_condition, DYNAMIC_STOP_LOSS_SCHEMA),
        ("MaxPositionLimit", max_position_limit_condition, MAX_POSITION_LIMIT_SCHEMA),
        ("SharpeRatioMonitor", sharpe_ratio_monitor_condition, SHARPE_RATIO_MONITOR_SCHEMA),
        ("SortinoRatio", sortino_ratio_condition, SORTINO_RATIO_SCHEMA),
        ("CalmarRatio", calmar_ratio_condition, CALMAR_RATIO_SCHEMA),
        ("PortfolioOptimizer", portfolio_optimizer_condition, PORTFOLIO_OPTIMIZER_SCHEMA),
    ]

    for plugin_id, plugin_callable, schema in technical_plugins + position_plugins:
        try:
            registry.register(
                plugin_id=plugin_id,
                plugin_callable=plugin_callable,
                schema=schema,
            )
        except ValueError:
            pass


def get_plugin(plugin_id: str) -> Optional[Dict[str, Any]]:
    from programgarden_core.registry import PluginRegistry

    registry = PluginRegistry()
    schema = registry.get_schema(plugin_id)

    if schema:
        return {
            "id": schema.id,
            "name": schema.name,
            "category": schema.category.value if hasattr(schema.category, 'value') else schema.category,
            "version": schema.version,
            "description": schema.description,
            "products": [p.value if hasattr(p, 'value') else p for p in schema.products],
            "fields_schema": schema.fields_schema,
            "required_data": schema.required_data,
            "tags": schema.tags,
        }
    return None


def list_plugins(
    category: Optional[str] = None,
    product: Optional[str] = None,
) -> Dict[str, list]:
    from programgarden_core.registry import PluginRegistry

    registry = PluginRegistry()
    return registry.list_plugins(category=category, product=product)


__all__ = [
    "register_all_plugins",
    "get_plugin",
    "list_plugins",
]
