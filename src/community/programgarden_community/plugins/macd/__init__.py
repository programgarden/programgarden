
from typing import List, Dict, Any, Optional
from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType
from .._ta_common import apply_trigger, trigger_field_schema, trigger_locale_ko


MACD_SCHEMA = PluginSchema(
    id="MACD",
    name="MACD (Moving Average Convergence Divergence)",
    category=PluginCategory.TECHNICAL,
    version="3.0.0",
    description="Finds trend reversal points through crossovers of short and long moving averages. Bullish when MACD crosses above signal line, bearish when crossing below.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "fast_period": {
            "type": "int",
            "default": 12,
            "title": "Fast EMA Period",
            "ge": 2,
        },
        "slow_period": {
            "type": "int",
            "default": 26,
            "title": "Slow EMA Period",
            "ge": 5,
        },
        "signal_period": {
            "type": "int",
            "default": 9,
            "title": "Signal Period",
            "ge": 2,
        },
        "signal_type": {
            "type": "string",
            "default": "bullish_cross",
            "title": "Signal Type",
            "enum": ["bullish_cross", "bearish_cross"],
        },
        "trigger": trigger_field_schema(),
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=[],
    tags=["trend", "momentum"],
    output_fields={
        "macd": {"type": "float", "description": "MACD line value (fast EMA minus slow EMA)"},
        "signal": {"type": "float", "description": "Signal line value (EMA of MACD line)"},
        "histogram": {"type": "float", "description": "MACD histogram (MACD line minus signal line)"},
    },
    locales={
        "ko": {
            "name": "MACD (이동평균 수렴확산)",
            "description": "단기와 장기 이동평균의 교차를 통해 추세 전환점을 찾습니다. MACD 선이 신호선을 위로 돌파하면 상승 신호, 아래로 돌파하면 하락 신호로 해석합니다.",
            "fields.fast_period": "빠른 EMA 기간",
            "fields.slow_period": "느린 EMA 기간",
            "fields.signal_period": "신호 기간",
            "fields.signal_type": "신호 유형",
            **trigger_locale_ko(),
        },
    },
)


def calculate_ema(data: List[float], period: int) -> float:
    if len(data) < period:
        return data[-1] if data else 0
    multiplier = 2 / (period + 1)
    ema_values = [sum(data[:period]) / period]
    for price in data[period:]:
        ema_values.append((price - ema_values[-1]) * multiplier + ema_values[-1])
    return ema_values[-1]


def calculate_macd(prices: List[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    if len(prices) < slow + signal:
        return {"macd": 0, "signal": 0, "histogram": 0}
    
    if _usable_periods(fast, slow, signal):
        return _macd_points(prices, fast, slow, signal)[-1]
    
    fast_ema = calculate_ema(prices, fast)
    slow_ema = calculate_ema(prices, slow)
    macd_line = fast_ema - slow_ema
    
    macd_history = []
    for i in range(slow, len(prices) + 1):
        fe = calculate_ema(prices[:i], fast)
        se = calculate_ema(prices[:i], slow)
        macd_history.append(fe - se)
    
    signal_line = calculate_ema(macd_history, signal) if len(macd_history) >= signal else macd_line
    histogram = macd_line - signal_line
    
    return {
        "macd": round(macd_line, 4),
        "signal": round(signal_line, 4),
        "histogram": round(histogram, 4),
    }


def _usable_periods(*periods) -> bool:
    return all(isinstance(p, int) and p >= 1 for p in periods)


def _ema_points(data: List[float], period: int) -> List[float]:
    out: List[float] = []
    if len(data) < period:
        return list(data)
    multiplier = 2 / (period + 1)
    out.extend(data[:period - 1])
    ema = sum(data[:period]) / period
    out.append(ema)
    for price in data[period:]:
        ema = (price - ema) * multiplier + ema
        out.append(ema)
    return out


def _macd_points(prices: List[float], fast: int, slow: int, signal: int) -> List[dict]:
    fast_ema = _ema_points(prices, fast)
    slow_ema = _ema_points(prices, slow)
    macd_line = [fast_ema[i - 1] - slow_ema[i - 1] for i in range(slow, len(prices) + 1)]
    signal_ema = _ema_points(macd_line, signal)
    points = []
    for i in range(slow + signal, len(prices) + 1):
        line = macd_line[i - slow]
        signal_line = signal_ema[i - slow]
        histogram = line - signal_line
        points.append({
            "macd": round(line, 4),
            "signal": round(signal_line, 4),
            "histogram": round(histogram, 4),
        })
    return points


def calculate_macd_series(prices: List[float], fast: int = 12, slow: int = 26, signal_period: int = 9) -> List[dict]:
    if len(prices) < slow + signal_period:
        return []
    
    if _usable_periods(fast, slow, signal_period):
        return _macd_points(prices, fast, slow, signal_period)
    
    macd_values = []
    
    for i in range(slow + signal_period, len(prices) + 1):
        sub_prices = prices[:i]
        result = calculate_macd(sub_prices, fast, slow, signal_period)
        macd_values.append(result)
    
    return macd_values


async def macd_condition(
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
    
    fast = fields.get("fast_period", 12)
    slow = fields.get("slow_period", 26)
    signal_period = fields.get("signal_period", 9)
    signal_type = fields.get("signal_type", "bullish_cross")
    trigger = fields.get("trigger", "state")

    min_required = slow + signal_period
    
    if not data:
        symbol_results = []
        for sym_info in (symbols or []):
            if isinstance(sym_info, dict):
                symbol_results.append({
                    "symbol": sym_info.get("symbol", ""),
                    "exchange": sym_info.get("exchange", "UNKNOWN"),
                    "macd": 0,
                    "signal": 0,
                    "histogram": 0,
                    "error": "insufficient_data",
                    "error_detail": f"No data provided. Need at least {min_required} days. Check if HistoricalDataNode returned empty time_series.",
                })
        return {
            "passed_symbols": [],
            "failed_symbols": symbols or [],
            "symbol_results": symbol_results,
            "values": [],
            "result": False,
        }
    
    grouped_data: Dict[str, List[Dict[str, Any]]] = {}
    symbol_exchange_map: Dict[str, str] = {}
    
    for row in data:
        sym = row.get(symbol_field, "UNKNOWN")
        exch = row.get(exchange_field, "UNKNOWN")
        
        if sym not in grouped_data:
            grouped_data[sym] = []
            symbol_exchange_map[sym] = exch
        grouped_data[sym].append(row)
    
    if not symbols:
        symbols = [{"symbol": s, "exchange": symbol_exchange_map.get(s, "UNKNOWN")} for s in grouped_data.keys()]
    
    passed = []
    failed = []
    symbol_results = []
    values = []
    
    for sym_info in symbols:
        if isinstance(sym_info, dict):
            symbol = sym_info.get("symbol", "")
            exchange = sym_info.get("exchange", "UNKNOWN")
        else:
            symbol = str(sym_info)
            exchange = symbol_exchange_map.get(symbol, "UNKNOWN")
        
        sym_dict = {"exchange": exchange, "symbol": symbol}
        
        symbol_data = grouped_data.get(symbol, [])
        
        symbol_data = sorted(symbol_data, key=lambda x: x.get(date_field, ""))
        
        prices = [float(row.get(close_field, 0)) for row in symbol_data if row.get(close_field)]
        
        min_required = slow + signal_period
        
        if len(prices) < min_required:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol,
                "exchange": exchange,
                "macd": 0,
                "signal": 0,
                "histogram": 0,
                "error": "insufficient_data",
                "error_detail": f"Need {min_required} days, got {len(prices)} (raw rows: {len(symbol_data)})",
            })
            continue
        
        macd_data = calculate_macd(prices, fast, slow, signal_period)
        macd_series = calculate_macd_series(prices, fast, slow, signal_period)
        
        symbol_results.append({
            "symbol": symbol,
            "exchange": exchange,
            **macd_data,
        })
        
        time_series = []
        macd_start_idx = slow + signal_period - 1
        for i, macd_val in enumerate(macd_series):
            bar_idx = macd_start_idx + i
            if bar_idx < len(symbol_data):
                row = symbol_data[bar_idx]
                
                signal = None
                side = "long"
                hist = macd_val.get("histogram", 0)
                macd_line = macd_val.get("macd", 0)
                
                if i > 0:
                    prev_hist = macd_series[i-1].get("histogram", 0)
                    if prev_hist < 0 and hist >= 0:
                        signal = "buy"
                        side = "long"
                    elif prev_hist > 0 and hist <= 0:
                        signal = "sell"
                        side = "long"
                
                time_series.append({
                    "date": row.get(date_field, ""),
                    "open": row.get("open"),
                    "high": row.get("high"),
                    "low": row.get("low"),
                    "close": row.get(close_field),
                    "volume": row.get("volume"),
                    "macd": macd_val.get("macd"),
                    "macd_signal": macd_val.get("signal"),
                    "histogram": macd_val.get("histogram"),
                    "signal": signal,
                    "side": side,
                })
        
        values.append({
            "symbol": symbol,
            "exchange": exchange,
            "time_series": time_series,
        })
        
        macd_prev = macd_series[-2] if len(macd_series) >= 2 else None
        if signal_type == "bullish_cross":
            state_now = macd_data["histogram"] > 0 and macd_data["macd"] > 0
            state_prev = (
                (macd_prev["histogram"] > 0 and macd_prev["macd"] > 0)
                if macd_prev is not None else None
            )
        else:
            state_now = macd_data["histogram"] < 0 and macd_data["macd"] < 0
            state_prev = (
                (macd_prev["histogram"] < 0 and macd_prev["macd"] < 0)
                if macd_prev is not None else None
            )

        if apply_trigger(state_now, state_prev, trigger):
            passed.append(sym_dict)
        else:
            failed.append(sym_dict)
    
    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "values": values,
        "result": len(passed) > 0,
        "analysis": {
            "indicator": "MACD",
            "fast_period": fast,
            "slow_period": slow,
            "signal_period": signal_period,
            "signal_type": signal_type,
        },
    }


__all__ = ["macd_condition", "calculate_macd", "calculate_macd_series", "MACD_SCHEMA"]
