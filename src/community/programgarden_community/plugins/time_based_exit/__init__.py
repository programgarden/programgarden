
import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Set

from programgarden_core.registry import PluginSchema
from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

from .._position_qty import preserve_qty

logger = logging.getLogger(__name__)


risk_features: Set[str] = {"state"}

_STATE_PREFIX = "time_exit."
_STATE_SUFFIX = ".entry_date"

TIME_BASED_EXIT_SCHEMA = PluginSchema(
    id="TimeBasedExit",
    name="Time-based Exit",
    category=PluginCategory.POSITION,
    version="1.0.0",
    description="Generates exit signal when holding period exceeds configured days. Tracks entry date via strategy_state. Auto-cleans state for closed positions.",
    products=[ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES, ProductType.KOREA_STOCK],
    fields_schema={
        "max_hold_days": {
            "type": "int",
            "default": 5,
            "title": "Max Hold Days",
            "description": ("Maximum holding days before exit signal. 0 = every held position is an exit target on each "
                            "run this step runs (e.g. a sell-everything step behind a month-end gate)"),
            "ge": 0,
            "le": 365,
        },
        "warn_days": {
            "type": "int",
            "default": 0,
            "title": "Warn Days",
            "description": "Days before max to start warning (0 = disabled)",
            "ge": 0,
            "le": 365,
        },
    },
    required_data=["positions"],
    required_fields=[],
    optional_fields=[],
    tags=["exit", "time", "holding_period"],
    output_fields={
        "entry_date": {"type": "str", "description": "Entry date as first observed by this plugin (YYYY-MM-DD) - the first workflow cycle that saw the position, not the broker fill date"},
        "hold_days": {"type": "int", "description": "Number of days position has been held (today - entry_date)"},
        "max_hold_days": {"type": "int", "description": "Maximum allowed holding days"},
        "warn": {"type": "bool", "description": "Whether the warning threshold has been crossed"},
        "action": {"type": "str", "description": "Recommended action: 'exit', 'warn', 'hold', 'cleared', or 'skip'"},
        "reason": {"type": "str", "description": "Why the position was cleared or skipped (present on the 'cleared' and 'skip' actions)"},
    },
    locales={
        "ko": {
            "name": "시간 기반 청산",
            "description": "보유 기간이 설정된 일수를 초과하면 자동으로 청산 시그널을 발생시킵니다. 처음 관측한 날을 진입일로 기록해 추적합니다.",
            "fields.max_hold_days": "최대 보유 일수",
            "fields.warn_days": "경고 시작 일수 (0 = 비활성)",
        },
    },
)


def _entry_date_key(symbol: str) -> str:
    return f"{_STATE_PREFIX}{symbol}{_STATE_SUFFIX}"


def _sweep_stale_entry_dates(tracker: Any, present_symbols: Set[str]) -> List[str]:
    if tracker is None:
        return []
    load_states = getattr(tracker, "load_states", None)
    if not callable(load_states):
        return []
    removed: List[str] = []
    try:
        keys = list(load_states(_STATE_PREFIX).keys())
    except Exception as e:
        logger.warning(f"TimeBasedExit: 상태 정리용 조회 실패 (prefix={_STATE_PREFIX}): {e}")
        return []
    for key in keys:
        if not key.endswith(_STATE_SUFFIX):
            continue
        symbol = key[len(_STATE_PREFIX):-len(_STATE_SUFFIX)]
        if not symbol or symbol in present_symbols:
            continue
        try:
            tracker.delete_state(key)
            removed.append(symbol)
        except Exception as e:
            logger.warning(f"TimeBasedExit: 상태 정리 실패 ({key}): {e}")
    return removed


async def time_based_exit_condition(
    positions: Optional[List[Dict[str, Any]]] = None,
    fields: Optional[Dict[str, Any]] = None,
    context: Any = None,
    **kwargs,
) -> dict:
    if fields is None:
        fields = {}

    max_hold_days = fields.get("max_hold_days", 5)
    warn_days = fields.get("warn_days", 0)

    _tracker = getattr(context, "risk_tracker", None) if context else None
    has_state = _tracker is not None and all(
        hasattr(_tracker, name) for name in ("load_state", "save_state", "delete_state")
    )

    def get_state(key: str) -> Any:
        if has_state:
            return _tracker.load_state(key)
        return None

    def set_state(key: str, value: Any) -> None:
        if not has_state:
            return
        try:
            if not _tracker.save_state(key, value):
                logger.warning(
                    f"TimeBasedExit: 상태 저장 실패 ({key}) — 트래커가 False 를 돌려줌 "
                    "('state' feature 없음 또는 DB 쓰기 실패)"
                )
        except Exception as e:
            logger.warning(f"TimeBasedExit: 상태 저장 실패 ({key}): {e}")

    def delete_state(key: str) -> None:
        if not has_state:
            return
        try:
            _tracker.delete_state(key)
        except Exception as e:
            logger.warning(f"TimeBasedExit: 상태 삭제 실패 ({key}): {e}")

    positions = positions or []
    if not positions:
        stale = _sweep_stale_entry_dates(_tracker if has_state else None, set())
        return {
            "passed_symbols": [],
            "failed_symbols": [],
            "symbol_results": [],
            "values": [],
            "result": False,
            "analysis": {"error": "No positions data", "stale_state_cleared": stale},
        }

    today = date.today()
    today_str = today.isoformat()

    passed, failed, symbol_results = [], [], []
    present_symbols: Set[str] = set()

    for pos_data in positions:
        symbol = pos_data.get("symbol")
        if not symbol:
            continue
        present_symbols.add(symbol)
        raw_qty = pos_data.get("qty", pos_data.get("quantity", 0))
        exchange = pos_data.get("exchange") or pos_data.get("market_code", "UNKNOWN")
        exchange_map = {"81": "NYSE", "82": "NASDAQ", "83": "AMEX"}
        exchange_name = exchange_map.get(str(exchange), exchange)
        sym_dict = {"symbol": symbol, "exchange": exchange_name}

        qty = preserve_qty(raw_qty)
        if qty is None:
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol, "exchange": exchange_name,
                "action": "skip",
                "reason": (
                    f"보유 수량을 읽을 수 없어 보유 기간을 판정하지 못함 (qty={raw_qty!r})"
                ),
            })
            continue

        if qty <= 0:
            delete_state(_entry_date_key(symbol))
            failed.append(sym_dict)
            symbol_results.append({
                "symbol": symbol, "exchange": exchange_name,
                "action": "cleared", "reason": "Position closed",
            })
            continue

        entry_date_str = get_state(_entry_date_key(symbol))
        if not entry_date_str:
            entry_date_str = today_str
            set_state(_entry_date_key(symbol), entry_date_str)

        try:
            entry_date = date.fromisoformat(entry_date_str)
        except (ValueError, TypeError):
            logger.warning(
                f"TimeBasedExit: 저장된 진입일을 읽을 수 없어 오늘로 재설정 "
                f"(symbol={symbol}, value={entry_date_str!r})"
            )
            entry_date = today
            entry_date_str = today_str
            set_state(_entry_date_key(symbol), today_str)

        hold_days = (today - entry_date).days
        is_warn = warn_days > 0 and hold_days >= (max_hold_days - warn_days) and hold_days < max_hold_days
        is_exit = hold_days >= max_hold_days

        symbol_results.append({
            "symbol": symbol, "exchange": exchange_name,
            "entry_date": entry_date_str,
            "hold_days": hold_days,
            "max_hold_days": max_hold_days,
            "warn": is_warn,
            "action": "exit" if is_exit else ("warn" if is_warn else "hold"),
        })

        if is_exit:
            passed.append(sym_dict)
        else:
            failed.append(sym_dict)

    stale = _sweep_stale_entry_dates(_tracker if has_state else None, present_symbols)

    return {
        "passed_symbols": passed,
        "failed_symbols": failed,
        "symbol_results": symbol_results,
        "values": [],
        "result": len(passed) > 0,
        "analysis": {
            "indicator": "TimeBasedExit",
            "max_hold_days": max_hold_days,
            "warn_days": warn_days,
            "total_positions": len(positions),
            "exit_count": len(passed),
            "stale_state_cleared": stale,
        },
    }


__all__ = ["time_based_exit_condition", "TIME_BASED_EXIT_SCHEMA", "risk_features"]
