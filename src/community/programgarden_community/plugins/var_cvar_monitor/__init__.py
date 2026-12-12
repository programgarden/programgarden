
import logging
from typing import List, Dict, Any, Optional, Set
from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._position_qty import below_broker_lot, coerce_qty, half_position_qty

logger = logging.getLogger(__name__)


risk_features: Set[str] = {"events"}

VAR_CVAR_MONITOR_SCHEMA = PluginSchema(
    id="VarCvarMonitor",
    name="VaR/CVaR Monitor",
    category=PluginCategory.POSITION,
    version="1.0.0",
    description="Calculates Value at Risk (VaR) and Conditional VaR (CVaR/Expected Shortfall). Monitors portfolio risk and triggers alerts when thresholds are breached.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES],
    fields_schema={
        "lookback": {
            "type": "int",
            "default": 60,
            "title": "Lookback Period",
            "description": "Number of periods for VaR calculation",
            "ge": 20,
            "le": 500,
        },
        "confidence_level": {
            "type": "float",
            "default": 95.0,
            "title": "Confidence Level (%)",
            "description": "VaR confidence level",
            "enum": [90.0, 95.0, 99.0],
        },
        "var_method": {
            "type": "string",
            "default": "historical",
            "title": "VaR Method",
            "description": "VaR calculation method",
            "enum": ["historical", "parametric"],
        },
        "time_horizon": {
            "type": "int",
            "default": 1,
            "title": "Time Horizon (days)",
            "description": "VaR time horizon in trading days",
            "ge": 1,
            "le": 10,
        },
        "alert_threshold_pct": {
            "type": "float",
            "default": 5.0,
            "title": "Alert Threshold (%)",
            "description": "VaR threshold to trigger alert",
            "ge": 1.0,
            "le": 30.0,
        },
        "action": {
            "type": "string",
            "default": "alert_only",
            "title": "Action",
            "description": "Action when VaR exceeds threshold",
            "enum": ["alert_only", "reduce_position", "exit_all"],
        },
    },
    required_data=["data"],
    required_fields=["symbol", "exchange", "date", "close"],
    optional_fields=[],
    tags=["var", "cvar", "risk", "monitoring", "expected_shortfall"],
    output_fields={
        "var_pct": {"type": "float", "description": "Value at Risk over the configured time horizon (%)"},
        "cvar_pct": {"type": "float", "description": "Conditional VaR (Expected Shortfall) over the time horizon (%)"},
        "breached": {"type": "bool", "description": "Whether VaR exceeds the alert threshold"},
        "var_dollar": {"type": "float", "description": "Dollar VaR of the position (available when positions are provided; fractional share counts are kept, not truncated)"},
        "position_value": {"type": "float", "description": "Total position market value (available when positions are provided; fractional share counts are kept, not truncated)"},
        "position_value_unavailable_reason": {"type": "str", "description": "Present instead of var_dollar/position_value when the held quantity or current price could not be read"},
        "sell_quantity": {"type": "float", "description": "Quantity to sell - a number ONLY on the 'reduce_position' action: exactly half of the held quantity, never rounded up and never above the held quantity (fractional halves are kept; the order node truncates to the broker lot and reports the remainder). NOT always a number: on the 'exit_all' action this key carries the literal string \"all\" instead, meaning the whole position (that string is emitted on passed_symbols for the downstream order node to bind, never in symbol_results). Consumers must accept both shapes"},
        "sell_quantity_unavailable_reason": {"type": "str", "description": "Present only when an action needing a quantity triggered but the held quantity could not be read, so no sell quantity was emitted"},
        "reduce_skipped_reason": {"type": "str", "description": "Present when the 'reduce_position' half quantity is below 1 share: the order node truncates to the integer part (0) and builds no order, so the reduction silently does nothing this round"},
    },
    locales={
        "ko": {
            "name": "VaR/CVaR 모니터",
            "description": "VaR(Value at Risk)와 CVaR(조건부 VaR, Expected Shortfall)을 계산합니다. 포트폴리오 위험을 모니터링하고 한도 초과 시 경고를 발생시킵니다.",
            "fields.lookback": "VaR 계산 기간",
            "fields.confidence_level": "신뢰수준 (%)",
            "fields.var_method": "VaR 계산 방법 (historical/parametric)",
            "fields.time_horizon": "위험 기간 (영업일)",
            "fields.alert_threshold_pct": "경고 임계값 (%)",
            "fields.action": "조치 (alert_only/reduce_position/exit_all)",
        },
    },
)


_Z_SCORES = {90.0: 1.282, 95.0: 1.645, 99.0: 2.326}


def _calculate_historical_var(returns: List[float], confidence: float) -> float:
    if not returns:
        return 0.0
    sorted_returns = sorted(returns)
    idx = int(len(sorted_returns) * (1 - confidence / 100))
    idx = max(0, min(idx, len(sorted_returns) - 1))
    return abs(sorted_returns[idx])


def _calculate_parametric_var(returns: List[float], confidence: float) -> float:
    if len(returns) < 2:
        return 0.0
    mean_r = sum(returns) / len(returns)
    variance = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
    sigma = variance ** 0.5
    z = _Z_SCORES.get(confidence, 1.645)
    var = abs(mean_r - z * sigma)
    return var


async def var_cvar_monitor_condition(
    data: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_mapping: Optional[Dict[str, str]] = None,
    symbols: Optional[List[Dict[str, str]]] = None,
    positions: Optional[List[Dict[str, Any]]] = None,
    context: Any = None,
    **kwargs,
) -> Dict[str, Any]:
    position_map: Dict[str, Dict[str, Any]] = {}
    if positions:
        for p in positions:
            if isinstance(p, dict) and p.get("symbol"):
                position_map[p["symbol"]] = p

    mapping = field_mapping or {}
    close_field = mapping.get("close_field", "close")
    date_field = mapping.get("date_field", "date")
    symbol_field = mapping.get("symbol_field", "symbol")
    exchange_field = mapping.get("exchange_field", "exchange")

    lookback = fields.get("lookback", 60)
    confidence = fields.get("confidence_level", 95.0)
    var_method = fields.get("var_method", "historical")
    time_horizon = fields.get("time_horizon", 1)
    alert_threshold = fields.get("alert_threshold_pct", 5.0)
    action = fields.get("action", "alert_only")

    if not data or not isinstance(data, list):
        return {
            "passed_symbols": [], "failed_symbols": [],
            "symbol_results": [], "values": [],
            "result": False, "analysis": {"error": "No data provided"},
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

    if not symbols:
        symbols = [{"symbol": s, "exchange": symbol_exchange_map.get(s, "UNKNOWN")} for s in symbol_data_map]

    passed, failed, symbol_results, values = [], [], [], []
    breached_count = 0
    all_vars = []

    for sym_info in symbols:
        symbol = sym_info.get("symbol", "") if isinstance(sym_info, dict) else str(sym_info)
        exchange = sym_info.get("exchange", "UNKNOWN") if isinstance(sym_info, dict) else "UNKNOWN"
        sym_dict = {"symbol": symbol, "exchange": exchange}

        rows = symbol_data_map.get(symbol, [])
        if not rows:
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "No data"})
            values.append({"symbol": symbol, "exchange": exchange, "time_series": []})
            continue

        rows_sorted = sorted(rows, key=lambda x: x.get(date_field, ""))
        prices = [float(r.get(close_field, 0)) for r in rows_sorted if r.get(close_field) is not None]

        if len(prices) < lookback + 1:
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "Insufficient data"})
            values.append({"symbol": symbol, "exchange": exchange, "time_series": []})
            continue

        recent_prices = prices[-(lookback + 1):]
        returns = [
            (recent_prices[i] - recent_prices[i - 1]) / recent_prices[i - 1]
            for i in range(1, len(recent_prices))
            if recent_prices[i - 1] > 0
        ]

        if not returns:
            failed.append(sym_dict)
            symbol_results.append({"symbol": symbol, "exchange": exchange, "error": "No valid returns"})
            values.append({"symbol": symbol, "exchange": exchange, "time_series": []})
            continue

        if var_method == "parametric":
            var_1d = _calculate_parametric_var(returns, confidence)
        else:
            var_1d = _calculate_historical_var(returns, confidence)

        var_nd = var_1d * (time_horizon ** 0.5)
        var_pct = round(var_nd * 100, 4)

        var_cutoff = -var_1d
        tail_returns = [r for r in returns if r <= var_cutoff]
        if tail_returns:
            cvar_1d = abs(sum(tail_returns) / len(tail_returns))
        else:
            cvar_1d = var_1d
        cvar_nd = cvar_1d * (time_horizon ** 0.5)
        cvar_pct = round(cvar_nd * 100, 4)

        breached = var_pct > alert_threshold

        result_info = {
            "symbol": symbol, "exchange": exchange,
            "var_pct": var_pct,
            "cvar_pct": cvar_pct,
            "breached": breached,
        }

        if symbol in position_map:
            pos = position_map[symbol]
            current_price = coerce_qty(pos.get("current_price", 0))
            qty = coerce_qty(pos.get("qty", pos.get("quantity", 0)))
            if current_price is None or qty is None:
                result_info["position_value_unavailable_reason"] = (
                    "포지션 금액을 계산할 수 없음 "
                    f"(current_price={pos.get('current_price')!r}, "
                    f"qty={pos.get('qty', pos.get('quantity'))!r})"
                )
            else:
                position_value = current_price * qty
                result_info["var_dollar"] = round(position_value * var_nd, 2)
                result_info["position_value"] = round(position_value, 2)

        all_vars.append(var_pct)

        if breached:
            breached_count += 1
            if action == "exit_all":
                sym_dict["sell_quantity"] = "all"
            elif action == "reduce_position":
                if symbol in position_map:
                    raw_qty = position_map[symbol].get(
                        "qty", position_map[symbol].get("quantity", 0)
                    )
                    half = half_position_qty(raw_qty)
                    if half is None:
                        result_info["sell_quantity_unavailable_reason"] = (
                            f"보유 수량을 읽을 수 없어 축소 수량을 싣지 않음 (qty={raw_qty!r})"
                        )
                    else:
                        sym_dict["sell_quantity"] = half
                        result_info["sell_quantity"] = half
                        if below_broker_lot(half):
                            result_info["reduce_skipped_reason"] = (
                                f"축소 수량 {half!r} 주는 1주 미만이라 주문 송신부가 정수부(0)로 "
                                f"접어 주문을 만들지 않는다 — 보유 {raw_qty!r} 주에서 실제 축소가 "
                                "일어나지 않는다"
                            )
                else:
                    result_info["sell_quantity_unavailable_reason"] = (
                        "positions 입력에 해당 종목이 없어 축소 수량을 싣지 않음"
                    )
            passed.append(sym_dict)

            _tracker = getattr(context, "risk_tracker", None) if context else None
            if _tracker is not None and hasattr(_tracker, "record_risk_event"):
                try:
                    event_id = _tracker.record_risk_event(
                        event_type="var_breach",
                        severity="warning",
                        symbol=symbol,
                        details={"var_pct": var_pct, "threshold": alert_threshold, "action": action},
                    )
                    if event_id is None:
                        logger.warning(
                            "var_cvar_monitor: record_risk_event returned None for %s "
                            "(events feature off or DB write failed) — event not recorded", symbol
                        )
                except Exception as exc:
                    logger.warning("var_cvar_monitor: record_risk_event failed for %s: %s", symbol, exc)
            elif _tracker is not None:
                logger.warning(
                    "var_cvar_monitor: risk_tracker has no record_risk_event — var_breach for %s not recorded", symbol
                )
        else:
            failed.append(sym_dict)

        symbol_results.append(result_info)
        time_series = [{
            "var_pct": var_pct,
            "cvar_pct": cvar_pct,
            "breached": breached,
            "signal": "sell" if breached else None,
            "side": "short" if breached else None,
        }]
        values.append({"symbol": symbol, "exchange": exchange, "time_series": time_series})

    portfolio_var_pct = round(sum(all_vars) / len(all_vars), 4) if all_vars else 0
    portfolio_cvar_pct = round(
        sum(sr["cvar_pct"] for sr in symbol_results if "cvar_pct" in sr) / max(len(symbol_results), 1), 4
    )

    return {
        "passed_symbols": passed, "failed_symbols": failed,
        "symbol_results": symbol_results, "values": values,
        "result": len(passed) > 0,
        "analysis": {
            "indicator": "VarCvarMonitor",
            "var_method": var_method,
            "confidence_level": confidence,
            "time_horizon": time_horizon,
            "alert_threshold_pct": alert_threshold,
            "portfolio_var_pct": portfolio_var_pct,
            "portfolio_cvar_pct": portfolio_cvar_pct,
            "breached_count": breached_count,
            "total_symbols": len(symbol_results),
        },
    }


__all__ = ["var_cvar_monitor_condition", "VAR_CVAR_MONITOR_SCHEMA", "risk_features"]
