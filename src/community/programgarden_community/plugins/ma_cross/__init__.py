
import math
from typing import List, Dict, Any, Optional
from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType
from .._ta_common import apply_trigger, ema, trigger_field_schema, trigger_locale_ko


MA_TYPE_SMA = "sma"
MA_TYPE_EMA = "ema"
MA_TYPE_WMA = "wma"
MA_TYPES = (MA_TYPE_SMA, MA_TYPE_EMA, MA_TYPE_WMA)


MA_CROSS_SCHEMA = PluginSchema(
    id="MovingAverageCross",
    name="Moving Average Cross",
    category=PluginCategory.TECHNICAL,
    version="3.0.0",
    description=(
        "Golden Cross (bullish) when short MA crosses above long MA, Dead Cross (bearish) when crossing below. "
        "ma_type picks the moving average used for both lines: sma (default), ema or wma."
    ),
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "short_period": {"type": "int", "default": 5, "title": "Short MA Period"},
        "long_period": {"type": "int", "default": 20, "title": "Long MA Period"},
        "ma_type": {
            "type": "string",
            "default": MA_TYPE_SMA,
            "enum": list(MA_TYPES),
            "title": "Moving Average Type",
            "description": (
                "Moving average used for BOTH the short and the long line. "
                "sma: simple average (default, unchanged behaviour). "
                "ema: exponential average, starting from the SMA of the first period closes, "
                "then smoothed with k = 2/(period+1). "
                "wma: linearly weighted average (newest close weight = period, oldest = 1)."
            ),
        },
        "cross_type": {"type": "string", "default": "golden", "enum": ["golden", "dead"], "title": "Cross Type"},
        "trigger": trigger_field_schema(),
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=[],
    tags=["trend", "moving_average", "crossover"],
    output_fields={
        "short_ma": {"type": "float", "description": "Current short-period moving average value"},
        "long_ma": {"type": "float", "description": "Current long-period moving average value"},
        "status": {"type": "str", "description": "Trend status: 'bullish' or 'bearish'"},
    },
    locales={
        "ko": {
            "name": "이동평균선 크로스 (MA Cross)",
            "description": "단기 이동평균이 장기 이동평균을 위로 돌파하면 골든크로스(상승 신호), 아래로 돌파하면 데드크로스(하락 신호)로 해석합니다.",
            "fields.short_period": "단기 MA 기간",
            "fields.long_period": "장기 MA 기간",
            "fields.ma_type": (
                "이동평균 종류 — 단기·장기 선에 같은 종류를 씁니다. sma: 단순 이동평균(기본값). "
                "ema: 지수 이동평균(최근 종가에 더 큰 비중). wma: 가중 이동평균(최근 종가일수록 큰 가중치)."
            ),
            "fields.cross_type": "크로스 유형",
            **trigger_locale_ko(),
        },
    },
)


def calculate_sma(prices: List[float], period: int) -> float:
    if len(prices) < period:
        return prices[-1] if prices else 0
    return sum(prices[-period:]) / period


def calculate_sma_series(prices: List[float], period: int) -> List[float]:
    if len(prices) < period:
        return []
    return [sum(prices[i - period + 1:i + 1]) / period for i in range(period - 1, len(prices))]


def calculate_ema_series(prices: List[float], period: int) -> List[float]:
    if len(prices) < period:
        return []
    seed = sum(prices[:period]) / period
    return ema([seed] + list(prices[period:]), period)


def calculate_wma_series(prices: List[float], period: int) -> List[float]:
    if len(prices) < period:
        return []
    denom = period * (period + 1) / 2
    weights = range(1, period + 1)
    return [
        sum(w * p for w, p in zip(weights, prices[i - period + 1:i + 1])) / denom
        for i in range(period - 1, len(prices))
    ]


_MA_SERIES_FUNCS = {
    MA_TYPE_SMA: calculate_sma_series,
    MA_TYPE_EMA: calculate_ema_series,
    MA_TYPE_WMA: calculate_wma_series,
}


def _normalize_ma_type(value: Any) -> str:
    if value is None:
        return MA_TYPE_SMA
    text = str(value).strip().lower()
    return text or MA_TYPE_SMA


def detect_crossover(short_ma: List[float], long_ma: List[float], cross_type: str = "golden") -> List[int]:
    min_len = min(len(short_ma), len(long_ma))
    short_ma, long_ma = short_ma[-min_len:], long_ma[-min_len:]
    crossover_indices = []
    for i in range(1, min_len):
        if cross_type == "golden":
            if short_ma[i - 1] <= long_ma[i - 1] and short_ma[i] > long_ma[i]:
                crossover_indices.append(i)
        else:
            if short_ma[i - 1] >= long_ma[i - 1] and short_ma[i] < long_ma[i]:
                crossover_indices.append(i)
    return crossover_indices


async def ma_cross_condition(
    data: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_mapping: Optional[Dict[str, str]] = None,
    symbols: Optional[List[Dict[str, str]]] = None,
    **kwargs,
) -> dict:
    if field_mapping is None:
        field_mapping = {}
    
    close_field = field_mapping.get("close_field", "close")
    date_field = field_mapping.get("date_field", "date")
    symbol_field = field_mapping.get("symbol_field", "symbol")
    exchange_field = field_mapping.get("exchange_field", "exchange")
    
    short_period = fields.get("short_period", 5)
    long_period = fields.get("long_period", 20)
    cross_type = fields.get("cross_type", "golden")
    trigger = fields.get("trigger", "state")
    ma_type = _normalize_ma_type(fields.get("ma_type"))
    ma_series = _MA_SERIES_FUNCS.get(ma_type)
    
    if not data:
        return {"passed_symbols": [], "failed_symbols": symbols or [], "symbol_results": [], "values": [], "result": False}
    
    grouped_data: Dict[str, List[Dict[str, Any]]] = {}
    symbol_exchange_map: Dict[str, str] = {}
    
    for row in data:
        sym = row.get(symbol_field, "UNKNOWN")
        if sym not in grouped_data:
            grouped_data[sym] = []
            symbol_exchange_map[sym] = row.get(exchange_field, "UNKNOWN")
        grouped_data[sym].append(row)
    
    if not symbols:
        symbols = [{"symbol": s, "exchange": symbol_exchange_map.get(s, "UNKNOWN")} for s in grouped_data.keys()]
    
    passed, failed, symbol_results, values = [], [], [], []
    
    for sym_info in symbols:
        symbol = sym_info.get("symbol", "") if isinstance(sym_info, dict) else str(sym_info)
        exchange = sym_info.get("exchange", "UNKNOWN") if isinstance(sym_info, dict) else symbol_exchange_map.get(symbol, "UNKNOWN")
        sym_dict = {"exchange": exchange, "symbol": symbol}
        
        symbol_data = sorted(grouped_data.get(symbol, []), key=lambda x: x.get(date_field, ""))
        prices = [float(row.get(close_field, 0)) for row in symbol_data if row.get(close_field)]
        
        if ma_series is None:
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "invalid_ma_type"})
            continue

        if ma_type != MA_TYPE_SMA and not all(math.isfinite(p) for p in prices):
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "non_finite_close"})
            continue

        if len(prices) < long_period + 1:
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "insufficient_data"})
            continue
        
        short_ma_series = ma_series(prices, short_period)
        long_ma_series = ma_series(prices, long_period)
        current_short_ma = short_ma_series[-1] if short_ma_series else 0
        current_long_ma = long_ma_series[-1] if long_ma_series else 0
        
        is_bullish = current_short_ma > current_long_ma
        bull_prev = None
        if len(short_ma_series) >= 2 and len(long_ma_series) >= 2:
            bull_prev = short_ma_series[-2] > long_ma_series[-2]
        symbol_results.append({
            "symbol": symbol, "exchange": exchange,
            "short_ma": round(current_short_ma, 4), "long_ma": round(current_long_ma, 4),
            "status": "bullish" if is_bullish else "bearish",
        })
        
        price_rows = [row for row in symbol_data if row.get(close_field)]
        n_prices = len(prices)
        short_off = n_prices - len(short_ma_series)
        long_off = n_prices - len(long_ma_series)
        time_series = []
        prev_pair = None
        for i in range(max(short_off, long_off, 0), n_prices):
            row = price_rows[i]
            short_ma = short_ma_series[i - short_off]
            long_ma = long_ma_series[i - long_off]

            signal = None
            side = "long"
            if prev_pair is not None:
                prev_short, prev_long = prev_pair
                if prev_short <= prev_long and short_ma > long_ma:
                    signal = "buy"
                elif prev_short >= prev_long and short_ma < long_ma:
                    signal = "sell"
            prev_pair = (short_ma, long_ma)

            time_series.append({
                "date": row.get(date_field, ""),
                "close": row.get(close_field),
                "short_ma": round(short_ma, 4),
                "long_ma": round(long_ma, 4),
                "signal": signal,
                "side": side,
            })
        
        values.append({"symbol": symbol, "exchange": exchange, "time_series": time_series})
        
        if cross_type == "golden":
            state_now = is_bullish
            state_prev = bull_prev
        elif cross_type == "dead":
            state_now = not is_bullish
            state_prev = (not bull_prev) if bull_prev is not None else None
        else:
            state_now = False
            state_prev = False

        if apply_trigger(state_now, state_prev, trigger):
            passed.append(sym_dict)
        else:
            failed.append(sym_dict)
    
    analysis = {"indicator": "MovingAverageCross", "short_period": short_period, "long_period": long_period, "cross_type": cross_type}
    if ma_type != MA_TYPE_SMA:
        analysis["ma_type"] = ma_type

    return {
        "passed_symbols": passed, "failed_symbols": failed,
        "symbol_results": symbol_results, "values": values,
        "result": len(passed) > 0,
        "analysis": analysis,
    }


__all__ = [
    "ma_cross_condition",
    "calculate_sma",
    "calculate_sma_series",
    "calculate_ema_series",
    "calculate_wma_series",
    "detect_crossover",
    "MA_TYPES",
    "MA_CROSS_SCHEMA",
]
