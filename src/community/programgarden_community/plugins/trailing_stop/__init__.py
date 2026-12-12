
from typing import Any, ClassVar, Dict, List, Optional, Set

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._position_qty import Qty, preserve_qty


risk_features: Set[str] = {"hwm"}


TRAILING_STOP_SCHEMA = PluginSchema(
    id="TrailingStop",
    name="Trailing Stop",
    category=PluginCategory.POSITION,
    version="2.1.0",
    description="Automatically adjusts unfilled order prices to track current price. With risk_tracker, provides HWM trailing stop: fixed percent (trail_percent) or ratio-based scaling (trail_ratio).",
    products=[ProductType.OVERSEAS_STOCK, ProductType.KOREA_STOCK],
    required_fields=["symbol", "exchange", "close"],
    optional_fields=["quantity", "date"],
    fields_schema={
        "price_gap_percent": {
            "type": "float",
            "default": 0.5,
            "title": "Price Gap (%)",
            "description": (
                "Order-modification mode ONLY: how far an UNFILLED order's price may sit from the "
                "current price before it is re-priced. NOT a trailing-stop percent — for 'sell when "
                "the price falls N% from its high' set trail_percent instead."
            ),
        },
        "max_modifications": {
            "type": "int",
            "default": 5,
            "title": "Max Modifications",
        },
        "trail_ratio": {
            "type": "float",
            "default": 0.3,
            "title": "Trailing Ratio",
            "description": "Trailing ratio (profit% x ratio = allowed drawdown). 0.3 = 30% of profit",
        },
        "trail_percent": {
            "type": "float",
            "default": 0.0,
            "title": "Fixed Trail (%)",
            "description": "Fixed trailing-stop percent off the high-water mark. E.g. 5.0 = sell when price falls 5% from HWM (the field for '최고가 대비 N% 하락' / 'N% below the high' — not price_gap_percent). 0 disables fixed mode and uses trail_ratio scaling instead.",
        },
    },
    tags=["modify", "tracking", "trailing_stop"],
    output_fields={
        "signal": {"type": "str", "description": "Trading signal: 'sell' (trailing stop triggered) or 'hold'"},
        "hwm_price": {"type": "float", "description": "High-water mark price tracked by risk_tracker"},
        "current_price": {"type": "float", "description": "Current market price"},
        "drawdown_pct": {"type": "float", "description": "Current drawdown from high-water mark (%)"},
        "threshold_pct": {"type": "float", "description": "Allowed drawdown threshold (%) before sell signal"},
        "profit_pct": {"type": "float", "description": "Profit percentage from entry to high-water mark"},
    },
    locales={
        "ko": {
            "name": "가격 추적 정정 (Trailing Stop)",
            "description": "미체결 주문의 가격을 현재가에 맞춰 자동 정정합니다. risk_tracker 연동 시 비율 기반 스케일링 트레일링 스탑을 제공합니다.",
            "fields.price_gap_percent": "미체결 주문 가격 차이 (%) — 정정용 (고점 대비 하락폭은 trail_percent)",
            "fields.max_modifications": "최대 정정 횟수",
            "fields.trail_ratio": "트레일링 비율 (수익률 × 비율 = 허용 하락폭)",
            "fields.trail_percent": "고정 트레일링 % (고점 대비 하락폭, 0=비율 모드)",
        },
    },
)


async def trailing_stop_condition(
    data: Optional[List[Dict[str, Any]]] = None,
    fields: Optional[Dict[str, Any]] = None,
    symbols: Optional[List[Dict[str, str]]] = None,
    context: Any = None,
    target_orders: Optional[list] = None,
    ohlcv_data: Optional[dict] = None,
    **kwargs,
) -> dict:
    if fields is None:
        fields = {}

    if context and hasattr(context, "risk_tracker") and context.risk_tracker:
        trail_ratio = fields.get("trail_ratio", 0.3)
        try:
            trail_percent = float(fields.get("trail_percent", 0.0) or 0.0)
        except (TypeError, ValueError):
            trail_percent = 0.0
        target_symbols = symbols or []

        latest_close: Dict[str, float] = {}
        latest_qty: Dict[str, Qty] = {}
        for row in data or []:
            if not isinstance(row, dict):
                continue
            row_sym = row.get("symbol")
            if not row_sym:
                continue
            row_qty = row.get("quantity", row.get("qty"))
            if row_qty is not None:
                qty_val = preserve_qty(row_qty)
                if qty_val is not None:
                    latest_qty[row_sym] = qty_val
            row_close = row.get("close")
            if row_close is None:
                continue
            try:
                close_val = float(row_close)
            except (TypeError, ValueError):
                continue
            if close_val > 0:
                latest_close[row_sym] = close_val

        passed_symbols = []
        failed_symbols = []
        symbol_results = []

        for sym_info in target_symbols:
            sym = sym_info.get("symbol", "") if isinstance(sym_info, dict) else sym_info
            exchange = sym_info.get("exchange", "") if isinstance(sym_info, dict) else ""

            hwm = context.risk_tracker.get_hwm(sym)
            close_val = latest_close.get(sym)
            if hwm is not None and close_val is not None:
                context.risk_tracker.update_price(sym, exchange, close_val)
                hwm = context.risk_tracker.get_hwm(sym)

            if not hwm or hwm.hwm_price <= 0 or (trail_percent <= 0 and hwm.position_avg_price <= 0):
                failed_symbols.append({"symbol": sym, "exchange": exchange})
                symbol_results.append({
                    "symbol": sym, "exchange": exchange,
                    "signal": "hold", "reason": "HWM 데이터 없음",
                })
                continue
            if getattr(hwm, "verified", True) is False:
                failed_symbols.append({"symbol": sym, "exchange": exchange})
                symbol_results.append({
                    "symbol": sym, "exchange": exchange,
                    "signal": "hold", "reason": "재시작 후 계좌 확인 전이라 이전 고점을 쓰지 않음",
                })
                continue
            if trail_percent <= 0 and getattr(hwm, "origin", "own_order") == "account":
                failed_symbols.append({"symbol": sym, "exchange": exchange})
                symbol_results.append({
                    "symbol": sym, "exchange": exchange,
                    "signal": "hold", "reason": "계좌에서 처음 본 종목은 고정 trail_percent 로만 추적",
                })
                continue

            profit_pct = (
                float((hwm.hwm_price - hwm.position_avg_price) / hwm.position_avg_price * 100)
                if hwm.position_avg_price > 0 else None
            )
            if trail_percent > 0:
                threshold = trail_percent
            else:
                threshold = max(profit_pct * trail_ratio, 1.0)
            drawdown = float(hwm.drawdown_pct)

            triggered = (drawdown >= threshold) if trail_percent > 0 else (drawdown > threshold)
            if triggered:
                live_qty = None
                if isinstance(sym_info, dict):
                    q = sym_info.get("quantity", sym_info.get("qty"))
                    if q is not None:
                        live_qty = preserve_qty(q)
                if live_qty is None:
                    live_qty = latest_qty.get(sym)
                if live_qty is not None:
                    trail_qty = live_qty
                else:
                    trail_qty = preserve_qty(getattr(hwm, "position_qty", 0) or 0)
                    if trail_qty is None:
                        trail_qty = 0
                passed_symbols.append({
                    "symbol": sym,
                    "exchange": exchange,
                    "quantity": trail_qty,
                    "close_side": "sell",
                })
                symbol_results.append({
                    "symbol": sym, "exchange": exchange,
                    "signal": "sell",
                    "reason": f"drawdown {drawdown:.1f}% > threshold {threshold:.1f}%",
                    "hwm_price": float(hwm.hwm_price),
                    "current_price": float(hwm.current_price),
                    "drawdown_pct": drawdown,
                    "threshold_pct": threshold,
                    "profit_pct": profit_pct,
                })
            else:
                failed_symbols.append({"symbol": sym, "exchange": exchange})
                symbol_results.append({
                    "symbol": sym, "exchange": exchange,
                    "signal": "hold",
                    "drawdown_pct": drawdown,
                    "threshold_pct": threshold,
                    "profit_pct": profit_pct,
                })

        return {
            "result": len(passed_symbols) > 0,
            "passed_symbols": passed_symbols,
            "failed_symbols": failed_symbols,
            "symbol_results": symbol_results,
        }

    if target_orders is None:
        target_orders = []
    if ohlcv_data is None:
        ohlcv_data = {}

    gap_percent = fields.get("price_gap_percent", 0.5)
    max_mods = fields.get("max_modifications", 5)

    modified = []

    for order in target_orders:
        symbol = order.get("symbol")

        symbol_data = ohlcv_data.get(symbol, {})
        if isinstance(symbol_data, list) and symbol_data:
            current_price = symbol_data[-1].get("close", order.get("price", 100))
        elif isinstance(symbol_data, dict):
            current_price = symbol_data.get("close", symbol_data.get("current_price", order.get("price", 100)))
        else:
            current_price = order.get("price", 100)

        if order.get("side") == "buy":
            new_price = current_price * (1 - gap_percent / 100)
        else:
            new_price = current_price * (1 + gap_percent / 100)

        modified.append({
            "order_id": order.get("order_id"),
            "old_price": order.get("price"),
            "new_price": round(new_price, 2),
            "status": "modified",
        })

    return {
        "modified_orders": modified,
        "total_count": len(modified),
    }


__all__ = ["trailing_stop_condition", "TRAILING_STOP_SCHEMA", "risk_features"]
