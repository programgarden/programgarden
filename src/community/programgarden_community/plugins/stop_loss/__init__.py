
from typing import Any, Dict, List, Optional

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._position_qty import coerce_number, preserve_qty
from .._tick_exit import evaluate_tick_exit, ticks_arg, validate_ticks


STOP_LOSS_SCHEMA = PluginSchema(
    id="StopLoss",
    name="Stop Loss",
    category=PluginCategory.POSITION,
    version="3.2.0",
    description="Sells when a loss exceeds the set threshold to prevent larger losses. The threshold is either a percent (stop_percent, e.g. -3% loss) or a tick distance from the entry price (stop_ticks, e.g. 20 ticks; the per-symbol tick size comes from the futures contract, so long and short are both handled). Give one, not both.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "stop_percent": {
            "type": "float",
            "default": -3.0,
            "title": "Stop Loss (%)",
            "description": "Loss threshold as a negative percent (e.g. -3.0 = sell at a -3% loss). Must be < 0. Mutually exclusive with stop_ticks.",
            "lt": 0.0,
        },
        "stop_ticks": {
            "type": "float",
            "title": "Stop Loss (ticks)",
            "description": "Loss distance as a positive number of ticks from the entry price (e.g. 20 = stop 20 ticks away). The per-symbol tick size is read from the position, never a literal: overseas futures from the contract, US overseas stock from the broker's quote unit, Korean stock from the KRX price band at the entry price. A long stops below entry, a short above (stocks are long only). When the tick size is missing/unknown for a symbol the stop is not evaluated and the position is reported as skipped — this includes a non-US overseas stock; and, until a Korean instrument-type read exists, a Korean-stock tick stop works ONLY for an entry price from 2,000원 to under 5,000원 (the band where a regular stock, an ETF/ETN and an ELW share the same 5원 tick) and skips with a reason at every other Korean entry price. Mutually exclusive with stop_percent.",
            "gt": 0.0,
        },
    },
    required_data=["positions"],
    required_fields=[],
    optional_fields=[],
    tags=["exit", "risk", "realtime"],
    output_fields={
        "pnl_rate": {"type": "float", "description": "Current P&L rate (%)"},
        "current_price": {"type": "float", "description": "Current market price (absent when it could not be read; see current_price_unavailable_reason)"},
        "current_price_unavailable_reason": {"type": "str", "description": "Present when the position's current_price could not be read as a number (display only - the stop decision does not use it)"},
        "stop_percent": {"type": "float", "description": "Stop loss threshold (%) (percent mode)"},
        "triggered": {"type": "bool", "description": "Whether stop loss was triggered (percent: pnl_rate <= stop_percent; ticks: long current_price <= entry - N*tick, short current_price >= entry + N*tick)"},
        "stop_ticks": {"type": "float", "description": "Stop distance in ticks (tick mode)"},
        "direction": {"type": "str", "description": "Tick mode: position direction used ('long' stops below entry, 'short' above)"},
        "entry_price": {"type": "float", "description": "Tick mode: the entry price the tick distance is measured from"},
        "tick_size": {"type": "float", "description": "Tick mode: the per-symbol price tick read from the contract (o3105 UntPrc); absent/unreadable → the position is skipped"},
        "stop_distance": {"type": "float", "description": "Tick mode: price distance of the stop from entry (stop_ticks * tick_size)"},
        "stop_price": {"type": "float", "description": "Tick mode: the computed stop price (entry -/+ stop_ticks*tick_size for long/short)"},
        "action": {"type": "str", "description": "'skip' when a value needed for the stop could not be read (pnl_rate/quantity in percent mode; tick_size/entry_price/current_price/quantity in tick mode), so the stop was not evaluated (present only on skipped positions)"},
        "reason": {"type": "str", "description": "Why the position was skipped: names the unreadable field(s) and their raw values (present on the 'skip' action)"},
    },
    locales={
        "ko": {
            "name": "손절 라인 (Stop Loss)",
            "description": "보유 종목의 손실이 설정한 기준을 넘으면 매도하여 더 큰 손실을 방지합니다. 기준은 비율(예: -3% 손실) 또는 진입가에서의 틱 거리(예: 20틱)이며, 둘 중 하나만 설정합니다. 틱 거리는 종목의 호가단위를 읽어 계산해 롱·숏 모두 처리합니다.",
            "fields.stop_percent": "손절 비율 (%)",
            "fields.stop_ticks": "손절 틱 거리 (진입가에서 N틱)",
        },
    },
)


async def stop_loss_condition(
    positions: Optional[List[Dict[str, Any]]] = None,
    fields: Optional[Dict[str, Any]] = None,
    **kwargs,
) -> dict:
    if fields is None:
        fields = {}

    ticks_value, ticks_key = ticks_arg(fields, "stop_ticks")
    percent_set = ("stop_percent" in fields and fields["stop_percent"] is not None) or (
        "percent" in fields and fields["percent"] is not None)
    if ticks_value is not None:
        if percent_set:
            raise ValueError(
                "StopLoss: give either 'stop_percent' (percent) or 'stop_ticks' (tick distance), not both. "
                "Percent is a loss rate; ticks is a distance from the entry price in the contract's tick size."
            )
        return await _stop_loss_tick(positions, validate_ticks(ticks_value, ticks_key, "StopLoss"))

    stop_percent = fields.get("stop_percent", fields.get("percent", -3.0))
    try:
        stop_percent = float(stop_percent)
    except (TypeError, ValueError):
        raise ValueError(
            f"StopLoss: 'stop_percent' must be a number, got {stop_percent!r}."
        )
    if stop_percent >= 0:
        raise ValueError(
            "StopLoss: 'stop_percent' must be negative "
            "(e.g. -3.0 means a -3% stop-loss line). "
            f"Got {stop_percent}. A zero or positive threshold can never trigger "
            "on a loss. To exit a position while it is in profit, use the "
            "ProfitTarget or TrailingStop plugin instead."
        )

    positions = positions or []
    if not positions:
        return {
            "passed_symbols": [],
            "failed_symbols": [],
            "symbol_results": [],
            "values": [],
            "result": False,
            "error": "positions 데이터가 없습니다. RealAccountNode 또는 AccountNode의 positions를 연결하세요.",
        }

    passed, failed, symbol_results = [], [], []

    for pos_data in positions:
        symbol = pos_data.get("symbol")
        if not symbol:
            continue
        exchange = pos_data.get("exchange") or pos_data.get("market_code", "UNKNOWN")

        exchange_map = {"81": "NYSE", "82": "NASDAQ", "83": "AMEX"}
        exchange_name = exchange_map.get(str(exchange), exchange)
        close_side = pos_data.get("close_side", "sell")

        raw_pnl_rate = pos_data.get("pnl_rate", 0)
        raw_current_price = pos_data.get("current_price", 0)
        raw_qty = pos_data.get("quantity", pos_data.get("qty", 0))

        pnl_rate = coerce_number(raw_pnl_rate)
        current_price = coerce_number(raw_current_price)
        quantity = preserve_qty(raw_qty)

        unreadable = []
        if pnl_rate is None:
            unreadable.append(f"pnl_rate={raw_pnl_rate!r}")
        if quantity is None:
            unreadable.append(f"quantity={raw_qty!r}")
        if unreadable:
            failed.append({"exchange": exchange_name, "symbol": symbol, "close_side": close_side})
            symbol_results.append({
                "symbol": symbol,
                "exchange": exchange_name,
                "stop_percent": stop_percent,
                "action": "skip",
                "reason": (
                    "포지션 값을 읽을 수 없어 손절을 평가하지 못함 ("
                    + ", ".join(unreadable) + ")"
                ),
            })
            continue

        sym_dict = {
            "exchange": exchange_name,
            "symbol": symbol,
            "quantity": quantity,
            "close_side": close_side,
        }

        triggered = pnl_rate <= stop_percent
        entry = {
            "symbol": symbol,
            "exchange": exchange_name,
            "pnl_rate": round(pnl_rate, 2),
            "stop_percent": stop_percent,
            "triggered": triggered,
        }
        if current_price is None:
            entry["current_price_unavailable_reason"] = (
                f"현재가를 읽을 수 없음 (current_price={raw_current_price!r})"
            )
        else:
            entry["current_price"] = current_price
        symbol_results.append(entry)

        if triggered:
            passed.append(sym_dict)
        else:
            failed.append(sym_dict)

    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "values": [],
        "result": len(passed) > 0,
        "analysis": {
            "indicator": "StopLoss",
            "stop_percent": stop_percent,
            "total_positions": len(positions),
            "triggered_count": len(passed),
        },
    }


async def _stop_loss_tick(positions: Optional[List[Dict[str, Any]]], stop_ticks: float) -> dict:
    positions = positions or []
    if not positions:
        return {
            "passed_symbols": [], "failed_symbols": [], "symbol_results": [], "values": [], "result": False,
            "error": "positions 데이터가 없습니다. RealAccountNode 또는 AccountNode의 positions를 연결하세요.",
        }

    passed, failed, symbol_results = [], [], []
    for pos_data in positions:
        symbol = pos_data.get("symbol")
        if not symbol:
            continue
        exchange = pos_data.get("exchange") or pos_data.get("market_code", "UNKNOWN")
        exchange_map = {"81": "NYSE", "82": "NASDAQ", "83": "AMEX"}
        exchange_name = exchange_map.get(str(exchange), exchange)
        close_side = pos_data.get("close_side", "sell")
        raw_qty = pos_data.get("quantity", pos_data.get("qty", 0))
        quantity = preserve_qty(raw_qty)

        verdict = evaluate_tick_exit(pos_data, stop_ticks, "stop")
        unreadable = []
        if quantity is None:
            unreadable.append(f"quantity={raw_qty!r}")
        if verdict.get("skip") or unreadable:
            reason = verdict.get("reason", "") if verdict.get("skip") else ""
            if unreadable:
                qreason = "청산 수량을 읽을 수 없음 (" + ", ".join(unreadable) + ")"
                reason = (reason + " / " + qreason) if reason else qreason
            failed.append({"exchange": exchange_name, "symbol": symbol, "close_side": close_side})
            symbol_results.append({
                "symbol": symbol, "exchange": exchange_name, "stop_ticks": stop_ticks,
                "direction": verdict.get("direction"), "action": "skip", "reason": reason,
            })
            continue

        triggered = verdict["triggered"]
        symbol_results.append({
            "symbol": symbol, "exchange": exchange_name, "direction": verdict["direction"],
            "entry_price": verdict["entry_price"], "current_price": verdict["current_price"],
            "tick_size": verdict["tick_size"], "stop_ticks": verdict["tick_distance"],
            "stop_distance": verdict["price_distance"], "stop_price": verdict["exit_price"],
            "triggered": triggered,
        })
        sym_dict = {"exchange": exchange_name, "symbol": symbol, "quantity": quantity, "close_side": close_side}
        (passed if triggered else failed).append(sym_dict)

    return {
        "passed_symbols": passed, "failed_symbols": failed, "symbol_results": symbol_results, "values": [],
        "result": len(passed) > 0,
        "analysis": {"indicator": "StopLoss", "mode": "ticks", "stop_ticks": stop_ticks,
                     "total_positions": len(positions), "triggered_count": len(passed)},
    }


__all__ = ["stop_loss_condition", "STOP_LOSS_SCHEMA"]
