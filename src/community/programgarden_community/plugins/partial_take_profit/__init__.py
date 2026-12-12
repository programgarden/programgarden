
import json
from typing import Any, Dict, List, Optional, Set

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._position_qty import (
    below_broker_lot,
    coerce_number,
    coerce_qty,
    partial_sell_qty,
    preserve_qty,
)


risk_features: Set[str] = {"state"}

PARTIAL_TAKE_PROFIT_SCHEMA = PluginSchema(
    id="PartialTakeProfit",
    name="Partial Take Profit",
    category=PluginCategory.POSITION,
    version="1.0.0",
    description="Multi-level partial take profit. Sells portions at different profit levels to lock in gains while maintaining exposure. Tracks completed levels via strategy_state.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES],
    fields_schema={
        "levels": {
            "type": "string",
            "default": '[{"pnl_pct": 5, "sell_pct": 50}, {"pnl_pct": 10, "sell_pct": 30}, {"pnl_pct": 20, "sell_pct": 20}]',
            "title": "Profit Levels (JSON)",
            "description": "JSON array of {pnl_pct, sell_pct} objects. pnl_pct: trigger profit %, sell_pct: portion to sell %",
        },
    },
    required_data=["positions"],
    required_fields=[],
    optional_fields=[],
    tags=["exit", "profit", "partial", "scaling"],
    output_fields={
        "pnl_rate": {"type": "float", "description": "Current P&L rate (%)"},
        "qty": {"type": "float", "description": "Current position quantity (fractional share counts are kept, not truncated; the raw unparsed value is echoed here on the 'skip' action that reports an unreadable quantity)"},
        "sell_quantity": {"type": "float", "description": "Quantity to sell at this partial take profit level (original quantity x sell_pct, capped at the held quantity; fractional results are kept, not truncated - the order node truncates to the broker lot and reports the remainder)"},
        "reason": {"type": "str", "description": "Why this level was skipped or cleared (present on 'skip' and 'cleared' actions)"},
        "sell_pct": {"type": "float", "description": "Percentage of position to sell (%)"},
        "level_index": {"type": "int", "description": "Index of the triggered profit level"},
        "remaining_levels": {"type": "int", "description": "Number of remaining profit levels not yet triggered"},
        "action": {"type": "str", "description": "Action taken: 'sell', 'hold', 'skip', or 'cleared'"},
        "reduce_skipped_reason": {"type": "str", "description": "Present on a 'sell' action whose sell quantity is below 1 share: the order node truncates to the integer part (0) and builds no order, so no sell actually happens this round"},
    },
    locales={
        "ko": {
            "name": "분할 익절",
            "description": "여러 단계에서 분할 매도하여 리스크를 줄이면서 수익을 확보합니다. 각 단계별 수익률 도달 시 지정 비율만큼 매도합니다.",
            "fields.levels": "익절 단계 (JSON 배열: [{pnl_pct: 수익률%, sell_pct: 매도비율%}])",
        },
    },
)


def _parse_levels(levels_raw: Any) -> List[Dict[str, float]]:
    if isinstance(levels_raw, list):
        return levels_raw
    if isinstance(levels_raw, str):
        try:
            parsed = json.loads(levels_raw)
            if isinstance(parsed, list):
                return parsed
        except (json.JSONDecodeError, TypeError):
            pass
    return [{"pnl_pct": 5, "sell_pct": 50}, {"pnl_pct": 10, "sell_pct": 30}, {"pnl_pct": 20, "sell_pct": 20}]


async def partial_take_profit_condition(
    positions: Optional[List[Dict[str, Any]]] = None,
    fields: Optional[Dict[str, Any]] = None,
    context: Any = None,
    **kwargs,
) -> dict:
    if fields is None:
        fields = {}

    levels = _parse_levels(fields.get("levels", None))

    positions = positions or []
    if not positions:
        return {
            "passed_symbols": [],
            "failed_symbols": [],
            "symbol_results": [],
            "values": [],
            "result": False,
            "analysis": {"error": "No positions data"},
        }

    _tracker = getattr(context, "risk_tracker", None) if context else None
    has_state = _tracker is not None and all(
        hasattr(_tracker, name) for name in ("load_state", "save_state", "delete_state")
    )

    async def get_state(key: str) -> Any:
        if has_state:
            return _tracker.load_state(key)
        return None

    async def set_state(key: str, value: Any) -> None:
        if has_state:
            _tracker.save_state(key, value)

    async def delete_state(key: str) -> None:
        if has_state:
            _tracker.delete_state(key)

    passed, failed, symbol_results = [], [], []

    for pos_data in positions:
        symbol = pos_data.get("symbol")
        if not symbol:
            continue
        raw_pnl_rate = pos_data.get("pnl_rate", 0)
        raw_qty = pos_data.get("qty", pos_data.get("quantity", 0))
        exchange = pos_data.get("exchange") or pos_data.get("market_code", "UNKNOWN")
        exchange_map = {"81": "NYSE", "82": "NASDAQ", "83": "AMEX"}
        exchange_name = exchange_map.get(str(exchange), exchange)
        close_side = pos_data.get("close_side", "sell")
        sym_dict = {"symbol": symbol, "exchange": exchange_name, "close_side": close_side}

        qty = preserve_qty(raw_qty)
        if qty is None:
            failed.append(sym_dict)
            skipped = {
                "symbol": symbol, "exchange": exchange_name,
                "qty": raw_qty,
                "action": "skip",
                "reason": (
                    f"보유 수량을 읽을 수 없어 분할 익절을 평가하지 못함 (qty={raw_qty!r})"
                ),
            }
            pnl_display = coerce_number(raw_pnl_rate)
            if pnl_display is not None:
                skipped["pnl_rate"] = round(pnl_display, 2)
            symbol_results.append(skipped)
            continue

        if qty <= 0:
            await delete_state(f"partial_tp.{symbol}.completed_levels")
            await delete_state(f"partial_tp.{symbol}.original_qty")
            failed.append(sym_dict)
            cleared = {
                "symbol": symbol, "exchange": exchange_name, "qty": qty,
                "action": "cleared", "reason": "Position closed",
            }
            pnl_display = coerce_number(raw_pnl_rate)
            if pnl_display is not None:
                cleared["pnl_rate"] = round(pnl_display, 2)
            symbol_results.append(cleared)
            continue

        pnl_rate = coerce_number(raw_pnl_rate)
        if pnl_rate is None:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol, "exchange": exchange_name, "qty": qty,
                "action": "skip",
                "reason": (
                    f"수익률을 읽을 수 없어 분할 익절을 평가하지 못함 (pnl_rate={raw_pnl_rate!r})"
                ),
            })
            continue

        completed_raw = await get_state(f"partial_tp.{symbol}.completed_levels")
        completed_levels = completed_raw if isinstance(completed_raw, list) else []

        original_qty_raw = await get_state(f"partial_tp.{symbol}.original_qty")
        original_qty_state = coerce_qty(original_qty_raw)
        original_qty = (
            original_qty_state
            if original_qty_state is not None and original_qty_state > 0
            else qty
        )

        triggered_level = None
        for idx, level in enumerate(levels):
            if idx in completed_levels:
                continue
            if pnl_rate >= level.get("pnl_pct", 0):
                triggered_level = (idx, level)
                break

        if triggered_level:
            level_idx, level = triggered_level
            sell_pct = level.get("sell_pct", 0)
            sell_quantity = partial_sell_qty(original_qty, sell_pct, qty)

            if sell_quantity is None:
                failed.append(sym_dict)
                symbol_results.append({
                    "symbol": symbol, "exchange": exchange_name,
                    "pnl_rate": round(pnl_rate, 2), "qty": qty,
                    "sell_pct": sell_pct, "level_index": level_idx,
                    "action": "skip",
                    "reason": (
                        "수량을 읽을 수 없어 부분 익절 수량을 계산하지 못함 "
                        f"(original_qty={original_qty!r}, sell_pct={sell_pct!r}, qty={qty!r})"
                    ),
                })
            elif sell_quantity > 0:
                new_completed = completed_levels + [level_idx]
                await set_state(f"partial_tp.{symbol}.completed_levels", new_completed)
                if not completed_levels:
                    await set_state(f"partial_tp.{symbol}.original_qty", qty)

                remaining_levels = len(levels) - len(new_completed)

                passed.append({**sym_dict, "quantity": sell_quantity})
                sold = {
                    "symbol": symbol, "exchange": exchange_name,
                    "pnl_rate": round(pnl_rate, 2), "qty": qty,
                    "sell_quantity": sell_quantity, "sell_pct": sell_pct,
                    "level_index": level_idx, "remaining_levels": remaining_levels,
                    "action": "sell",
                }
                if below_broker_lot(sell_quantity):
                    sold["reduce_skipped_reason"] = (
                        f"부분 익절 수량 {sell_quantity!r} 주는 1주 미만이라 주문 송신부가 "
                        "정수부(0)로 접어 주문을 만들지 않는다 — 이번 회차에는 실제 매도가 "
                        "일어나지 않는다"
                    )
                symbol_results.append(sold)
            else:
                failed.append(sym_dict)
                symbol_results.append({
                    "symbol": symbol, "exchange": exchange_name,
                    "pnl_rate": round(pnl_rate, 2), "qty": qty,
                    "sell_quantity": sell_quantity, "sell_pct": sell_pct,
                    "level_index": level_idx,
                    "action": "skip",
                    "reason": (
                        f"부분 익절 수량이 0 — 매도 비율 {sell_pct!r}% × 기준 수량 "
                        f"{original_qty!r} (보유 {qty!r})"
                    ),
                })
        else:
            remaining_levels = len(levels) - len(completed_levels)
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol, "exchange": exchange_name,
                "pnl_rate": round(pnl_rate, 2), "qty": qty,
                "completed_levels": len(completed_levels),
                "remaining_levels": remaining_levels,
                "action": "hold",
            })

    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "values": [],
        "result": len(passed) > 0,
        "analysis": {
            "indicator": "PartialTakeProfit",
            "levels": levels,
            "total_positions": len(positions),
            "triggered_count": len(passed),
        },
    }


__all__ = ["partial_take_profit_condition", "PARTIAL_TAKE_PROFIT_SCHEMA", "risk_features"]
