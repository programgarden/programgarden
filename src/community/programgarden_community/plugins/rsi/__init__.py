
from typing import List, Dict, Any, Optional
from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType
from .._ta_common import apply_trigger, trigger_field_schema, trigger_locale_ko


RSI_SCHEMA = PluginSchema(
    id="RSI",
    name="RSI (Relative Strength Index)",
    category=PluginCategory.TECHNICAL,
    version="3.0.0",
    description="Identifies overbought or oversold conditions. RSI below 30 suggests a buying opportunity, above 70 suggests a selling opportunity.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "period": {
            "type": "int",
            "default": 14,
            "title": "Period",
            "description": "RSI calculation period",
            "ge": 2,
            "le": 100,
        },
        "threshold": {
            "type": "float",
            "default": 30,
            "title": "Threshold",
            "description": "Overbought/oversold threshold value",
            "ge": 0,
            "le": 100,
        },
        "direction": {
            "type": "string",
            "default": "below",
            "title": "Direction",
            "description": "below: oversold, above: overbought",
            "enum": ["below", "above"],
        },
        "trigger": trigger_field_schema(),
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=[],
    tags=["momentum", "oscillator"],
    output_fields={
        "rsi": {"type": "float", "description": "RSI indicator value (0-100)"},
        "current_price": {"type": "float", "description": "Latest closing price"},
    },
    locales={
        "ko": {
            "name": "RSI (상대강도지수)",
            "description": "주가가 과매도(너무 많이 팔림) 또는 과매수(너무 많이 삼) 상태인지 판단합니다. RSI가 30 이하면 싸게 살 수 있는 기회, 70 이상이면 비싸게 팔 수 있는 기회를 나타냅니다.",
            "fields.period": "RSI 계산에 사용할 기간",
            "fields.threshold": "과매도/과매수 판단 기준값",
            "fields.direction": "방향 (below: 과매도, above: 과매수)",
            **trigger_locale_ko(),
        },
    },
)


def calculate_rsi(prices: List[float], period: int = 14) -> Optional[float]:
    if len(prices) < period + 1:
        return None
    
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    
    return _rsi_from_recent_deltas(deltas[-(period):], period)


def _rsi_from_recent_deltas(recent_deltas: List[float], period: int) -> float:
    gains = [d if d > 0 else 0 for d in recent_deltas]
    losses = [-d if d < 0 else 0 for d in recent_deltas]
    
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    
    if avg_loss == 0:
        return 100.0
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    
    return round(rsi, 2)


def calculate_rsi_series(prices: List[float], period: int = 14) -> List[float]:
    if len(prices) < period + 1:
        return []
    
    if not isinstance(period, int) or period < 1:
        return [calculate_rsi(prices[:i], period) for i in range(period + 1, len(prices) + 1)]
    
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    return [
        _rsi_from_recent_deltas(deltas[i - 1 - period:i - 1], period)
        for i in range(period + 1, len(prices) + 1)
    ]


async def rsi_condition(
    data: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_mapping: Optional[Dict[str, str]] = None,
    symbols: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    mapping = field_mapping or {}
    close_field = mapping.get("close_field", "close")
    date_field = mapping.get("date_field", "date")
    symbol_field = mapping.get("symbol_field", "symbol")
    exchange_field = mapping.get("exchange_field", "exchange")
    open_field = mapping.get("open_field", "open")
    high_field = mapping.get("high_field", "high")
    low_field = mapping.get("low_field", "low")
    volume_field = mapping.get("volume_field", "volume")
    
    period = fields.get("period", 14)
    threshold = fields.get("threshold", 30)
    direction = fields.get("direction", "below")
    trigger = fields.get("trigger", "state")
    
    if not data or not isinstance(data, list):
        return {
            "passed_symbols": [],
            "failed_symbols": [],
            "symbol_results": [],
            "values": [],
            "result": False,
            "analysis": {"error": "No data provided"},
        }
    
    symbol_data_map: Dict[str, List[Dict]] = {}
    symbol_exchange_map: Dict[str, str] = {}
    
    for row in data:
        if not isinstance(row, dict):
            continue
        sym = row.get(symbol_field, "")
        if not sym:
            continue
        
        if sym not in symbol_data_map:
            symbol_data_map[sym] = []
            symbol_exchange_map[sym] = row.get(exchange_field, "UNKNOWN")
        
        symbol_data_map[sym].append(row)
    
    if symbols:
        target_symbols = []
        for s in symbols:
            if isinstance(s, dict):
                target_symbols.append({
                    "symbol": s.get("symbol", ""),
                    "exchange": s.get("exchange", "UNKNOWN"),
                })
            else:
                target_symbols.append({"symbol": str(s), "exchange": "UNKNOWN"})
    else:
        target_symbols = [
            {"symbol": sym, "exchange": symbol_exchange_map.get(sym, "UNKNOWN")}
            for sym in symbol_data_map.keys()
        ]
    
    passed = []
    failed = []
    symbol_results = []
    values = []
    
    for sym_info in target_symbols:
        symbol = sym_info["symbol"]
        exchange = sym_info["exchange"]
        sym_dict = {"symbol": symbol, "exchange": exchange}
        
        rows = symbol_data_map.get(symbol, [])
        
        if not rows:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol,
                "exchange": exchange,
                "rsi": None,
                "current_price": None,
                "error": "No data",
            })
            values.append({
                "symbol": symbol,
                "exchange": exchange,
                "time_series": [],
            })
            continue
        
        rows_sorted = sorted(rows, key=lambda x: x.get(date_field, ""))
        
        prices = []
        for row in rows_sorted:
            price = row.get(close_field)
            if price is not None:
                try:
                    prices.append(float(price))
                except (ValueError, TypeError):
                    pass
        
        rsi_value = None
        rsi_prev = None
        current_price = prices[-1] if prices else None
        
        if len(prices) < period + 1:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol,
                "exchange": exchange,
                "rsi": None,
                "current_price": current_price,
                "error": f"insufficient_data: need {period + 1} closes, got {len(prices)}",
            })
            values.append({
                "symbol": symbol,
                "exchange": exchange,
                "time_series": [],
            })
            continue
        else:
            rsi_value = calculate_rsi(prices, period)
            rsi_series = calculate_rsi_series(prices, period)
            rsi_prev = rsi_series[-2] if len(rsi_series) >= 2 else None
            
            rsi_start_idx = period
            time_series_with_rsi = []
            for i, rsi_val in enumerate(rsi_series):
                row_idx = rsi_start_idx + i
                if row_idx < len(rows_sorted):
                    original_row = rows_sorted[row_idx]
                    
                    signal = None
                    side = "long"
                    if rsi_val is not None:
                        if direction == "below" and rsi_val < threshold:
                            signal = "buy"
                            side = "long"
                        elif direction == "above" and rsi_val > threshold:
                            signal = "sell"
                            side = "long"
                    
                    new_row = {
                        date_field: original_row.get(date_field, ""),
                        open_field: original_row.get(open_field),
                        high_field: original_row.get(high_field),
                        low_field: original_row.get(low_field),
                        close_field: original_row.get(close_field),
                        volume_field: original_row.get(volume_field),
                        "rsi": rsi_val,
                        "signal": signal,
                        "side": side,
                    }
                    time_series_with_rsi.append(new_row)
            
            values.append({
                "symbol": symbol,
                "exchange": exchange,
                "time_series": time_series_with_rsi,
            })
        
        symbol_results.append({
            "symbol": symbol,
            "exchange": exchange,
            "rsi": rsi_value,
            "current_price": current_price,
        })
        
        if rsi_value is not None:
            if direction == "below":
                state_now = rsi_value < threshold
                state_prev = (rsi_prev < threshold) if rsi_prev is not None else None
            else:
                state_now = rsi_value > threshold
                state_prev = (rsi_prev > threshold) if rsi_prev is not None else None

            if apply_trigger(state_now, state_prev, trigger):
                passed.append(sym_dict)
            else:
                failed.append(sym_dict)
        else:
            failed.append(sym_dict)
    
    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "result": len(passed) > 0,
        "values": values,
        "analysis": {
            "indicator": "RSI",
            "period": period,
            "threshold": threshold,
            "direction": direction,
            "comparison": f"RSI {'<' if direction == 'below' else '>'} {threshold}",
        },
    }


__all__ = ["rsi_condition", "calculate_rsi", "calculate_rsi_series", "RSI_SCHEMA"]
