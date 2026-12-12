
from typing import Any, Optional, List, Literal, Dict, ClassVar, TYPE_CHECKING
from pydantic import Field, field_validator

if TYPE_CHECKING:
    from programgarden_core.models.field_binding import FieldSchema

from programgarden_core.nodes.base import (
    BaseNode,
    NodeCategory,
    InputPort,
    OutputPort,
    ProductScope,
    BrokerProvider,
    HISTORICAL_DATA_FIELDS,
    HISTORICAL_VALUE_FIELDS,
)


class OverseasFuturesHistoricalDataNode(BaseNode):
    """
    해외선물 과거 데이터 조회 노드 (단일 종목)

    SplitNode와 함께 사용하여 개별 종목의 과거 OHLCV 데이터를 조회합니다.
    거래소: CME, EUREX, SGX, HKEX

    Item-based execution:
    - Input: symbol (단일 종목 {exchange, symbol})
    - Output: value (해당 종목의 과거 OHLCV 데이터)
    """

    type: Literal["OverseasFuturesHistoricalDataNode"] = "OverseasFuturesHistoricalDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasFuturesHistoricalDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    symbol: Optional[Dict[str, str]] = Field(
        default=None,
        description="Single symbol entry with exchange and symbol code",
    )
    symbols: Optional[List[Dict[str, str]]] = Field(
        default=None,
        description="Symbol list [{exchange, symbol}] — manual literal list; symbol (single) and upstream input take precedence",
    )
    start_date: str = Field(
        default="{{ date.months_ago(3, format='yyyymmdd') }}",
        description="Requested start date (YYYYMMDD or expression); not sent for minute periods.",
    )
    end_date: str = Field(
        default="{{ date.today(format='yyyymmdd') }}",
        description="Requested end date (YYYYMMDD or expression); not sent for minute periods.",
    )
    bar_unit: Optional[str] = Field(
        default=None,
        description="Bar kind: second (30-second only), minute, day, week, month. Takes precedence over the legacy `interval`.",
    )
    bar_size: Optional[int] = Field(
        default=None,
        description="Units per bar. second: 30 only. minute: 1..720 (LS o3103 makes the N-minute bar directly). day/week/month: 1.",
    )
    interval: Optional[str] = Field(
        default="1d",
        description="Deprecated legacy bar string (30s/1m/5m/15m/30m/1d/1w/1M); accepted for saved workflows and normalized to bar_unit/bar_size. Set bar_unit/bar_size in new workflows.",
    )
    max_pages: int = Field(
        default=10,
        description="Max LS continuation pages per symbol (TR TPS 1). o3103 minute history has no date input, so paging walks back until start_date or this cap; output coverage marks a bar truncated when the cap is hit. At most 20 (validation refuses more).",
    )
    adjust: Literal[False] = Field(
        default=False,
        description="Must remain false; only exact-contract prices are implemented, without rollover adjustment.",
    )

    @field_validator("interval", mode="before")
    @classmethod
    def normalize_legacy_interval(cls, value):
        aliases = {"1min": "1m", "5min": "5m", "15min": "15m", "30min": "30m"}
        return aliases.get(value, value) if isinstance(value, str) else value

    @classmethod
    def is_tool_enabled(cls) -> bool:
        return True

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Retrieve daily (or intraday) OHLCV history for an overseas futures contract (CME, EUREX, SGX, HKEX) for technical analysis or backtesting",
            "Feed historical candles into ConditionNode plugins (MACD, Bollinger, etc.) that operate on futures price series",
            "Use date expressions for daily/weekly/monthly request dates; minute requests do not send dates or guarantee a lookback window",
        ],
        "when_not_to_use": [
            "For overseas stock historical data — use OverseasStockHistoricalDataNode",
            "For Korean domestic stock history — use KoreaStockHistoricalDataNode",
            "When you only need the current quote snapshot — use OverseasFuturesMarketDataNode",
        ],
        "typical_scenarios": [
            "SplitNode.item → OverseasFuturesHistoricalDataNode → ConditionNode (Bollinger strategy on futures)",
            "OverseasFuturesHistoricalDataNode.value → BacktestEngineNode (futures strategy backtest)",
            "OverseasFuturesHistoricalDataNode.value → BenchmarkCompareNode (performance vs benchmark)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Returns time_series list of OHLCV candles: [{date, open, high, low, close, volume}, ...] ordered oldest-first",
        "Set the bar with two fields: bar_unit (second / minute / day / week / month) and bar_size. second reads a 30-second bar (bar_size 30); minute reads LS o3103; day/week/month read LS o3108 with bar_size 1. Overseas futures have no year bar",
        "bar_unit=minute accepts any bar_size 1..720: LS makes the N-minute bar directly (e.g. 2, 3, 45, 90, 240) with no client-side merging. Above ~720 LS collapses to one bar per session, so it is rejected",
        "A minute bar's time is the exchange's local time (Chicago for CME) as LS labels it; sessions realign each trading day and the last bar of a session is shorter when the session length is not a whole multiple of bar_size. The time LS puts on a minute bar is the bar's END (a 60-minute bar stamped 10:00 covers 09:00-10:00), so the newest bar can still be forming — drop it before treating bars as closed",
        "start_date / end_date accept YYYYMMDD strings or `{{ date.ago(N, format='yyyymmdd') }}` expressions. o3103 (minute) takes no dates, so continuation paging walks back until start_date or max_pages; o3108 (day/week/month) uses the date range",
        "adjust must remain false: exact-contract prices only, without rollover adjustment or month stitching",
        "The coverage port reports requested_start/served_first/served_last/pages/truncated/reason per symbol; truncated=true means max_pages was hit before start_date (raise max_pages, at most 20, to go further back)",
        "The legacy single `interval` field (30s/1m/5m/15m/30m/1d/1w/1M) is still accepted on saved workflows and normalized to bar_unit/bar_size",
        "is_tool_enabled=True — AI Agent can fetch futures history for technical analysis autonomously",
        "Item-based execution: pair with SplitNode to fetch OHLCV for multiple contracts",
        
        
        
        
        "The value port is one row object whose time_series lists bars of exactly {date, open, high, low, close, volume}; the values port is the array of such rows",
        "This ohlcv_data is not the realtime shape: a *RealMarketDataNode emits ohlcv_data as a symbol-keyed object of bar lists, although both are typed ohlcv_data",
        "A previous close is the close of the corresponding bar in time_series; a change cannot be computed from a single bar",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Binding `{{ nodes.historical.value }}` directly to ConditionNode data instead of `.time_series`",
            "reason": "The value port is a dict containing a `time_series` key — plugins expect a plain list of candle dicts.",
            "alternative": "Bind `{{ nodes.historical.value.time_series }}` to the ConditionNode data field.",
        },
        {
            "pattern": "Treating exact-contract observations as continuous or rollover-adjusted data",
            "reason": "Rollover adjustment and cross-contract stitching are not implemented.",
            "alternative": "Keep adjust=False and verify this contract has the needed data; do not substitute internal history.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "60-day daily history for Bollinger strategy on E-mini S&P",
            "description": "Fetch 60 days of ESH26 daily OHLCV and compute Bollinger Bands for a mean-reversion signal.",
            "workflow_snippet": {
                "id": "overseas_futures_historical_bollinger",
                "name": "Futures Bollinger Strategy",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'ESH26', 'exchange': 'CME'}]},
                    {"id": "historical", "type": "OverseasFuturesHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(60, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "day", "bar_size": 1, "adjust": False},
                    {"id": "condition", "type": "ConditionNode", "plugin": "BollingerBands", "items": {"from": "{{ item.time_series }}", "extract": {"symbol": "{{ item.symbol }}", "exchange": "{{ item.exchange }}", "date": "{{ row.date }}", "close": "{{ row.close }}"}}, "fields": {"period": 20, "std": 2.0, "direction": "below_lower"}},
                {'id': 'split_results', 'type': 'AggregateNode', 'mode': 'collect'}],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "historical"},
                    {"from": "broker", "to": "historical"},
                    {"from": "historical", "to": "condition"},
                {'from': 'condition', 'to': 'split_results'}],
                "credentials": [
                    {
                        "credential_id": "broker_cred",
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "value.time_series: [{date, open, high, low, close, volume}, ...]. ConditionNode computes upper/lower bands and emits signal.",
        },
        {
            "title": "HKEX mini-futures intraday scan",
            "description": "Fetch 30-minute bars for HKEX mini-futures (bar_unit=minute, bar_size=30 → LS o3103, continuation paging back to the requested start) and feed MACD.",
            "workflow_snippet": {
                "id": "overseas_futures_historical_hkex_macd",
                "name": "HKEX Intraday MACD",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'MHIH26', 'exchange': 'HKEX'}]},
                    {"id": "historical", "type": "OverseasFuturesHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(10, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "minute", "bar_size": 30, "adjust": False},
                    {"id": "condition", "type": "ConditionNode", "plugin": "MACD", "items": {"from": "{{ item.time_series }}", "extract": {"symbol": "{{ item.symbol }}", "exchange": "{{ item.exchange }}", "date": "{{ row.date }}", "close": "{{ row.close }}"}}, "fields": {"fast": 12, "slow": 26, "signal": 9, "direction": "bullish_cross"}},
                {'id': 'split_results', 'type': 'AggregateNode', 'mode': 'collect'}],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "historical"},
                    {"from": "broker", "to": "historical"},
                    {"from": "historical", "to": "condition"},
                {'from': 'condition', 'to': 'split_results'}],
                "credentials": [
                    {
                        "credential_id": "broker_cred",
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "value.time_series of 30-minute bars paged back toward start_date; coverage reports truncated=true if max_pages was hit first. The newest bar may still be forming.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "The `symbol` field takes a single {exchange, symbol} dict — bind to `{{ nodes.split.item }}` for multi-contract iteration. "
            "Exchange values: CME, EUREX, SGX, HKEX. Symbol includes contract month code (e.g., ESH26). "
            "start_date / end_date: use `{{ date.ago(N, format='yyyymmdd') }}` for rolling lookback. "
            "Set bar_unit (second / minute / day / week / month) and bar_size: second=30, minute 1..720 (o3103), day/week/month with bar_size 1 (o3108). "
            "o3103 minute history takes no dates — continuation paging walks back to start_date (capped by max_pages)."
        ),
        "output_consumption": (
            "The `value` port emits {symbol, exchange, time_series: [{date, open, high, low, close, volume}, ...]}. "
            "Access via `{{ nodes.historical.value.time_series }}` for ConditionNode plugins."
        ),
        "common_combinations": [
            "SplitNode.item → OverseasFuturesHistoricalDataNode → ConditionNode (technical signal on futures history)",
            "OverseasFuturesHistoricalDataNode.value → BacktestEngineNode (futures backtest)",
            "OverseasFuturesHistoricalDataNode.value → LineChartNode (price history display)",
        ],
        "pitfalls": [
            "Per-symbol loop (`symbol: {{ item }}` over an upstream list): after the loop `value` is a LIST, one entry per symbol — a later `nodes.<id>.value.time_series` reads nothing. In a step that runs per symbol read `{{ item.time_series }}`; for every symbol at once read `{{ nodes.<id>.value.flatten('time_series') }}` with `{{ row.symbol }}`",
            "Several symbols in ONE run (a `symbols` list, no per-symbol loop upstream — e.g. `{{ nodes.account.held_symbols }}`): `value` holds one symbol only and is EMPTY with 2+ symbols. Bind `{{ nodes.<id>.values.flatten('time_series') }}` and read symbol/exchange per bar as `{{ row.symbol }}` / `{{ row.exchange }}` (works for 1..N symbols)",
            "`symbol: {{ item }}` / `{{ nodes.<split>.item }}` resolves only inside a per-symbol loop (auto-iterate over an upstream array, or a SplitNode branch). If the upstream array is empty for this run the node logs `No symbols to fetch` and returns an empty series — normal no-signal, not a defect. A `No symbols provided` WARNING means the symbol source is missing or the binding did not resolve",
            "Bind `.time_series` not `.value` to ConditionNode data — the value port wraps the list in a dict",
            "Use OverseasFuturesBrokerNode (not OverseasStockBrokerNode) upstream",
            "Contract month codes change every quarter — update symbol (e.g., ESH26 → ESM26) when rolling",
        ],
    }

    _inputs: List[InputPort] = [
        InputPort(name="symbol", type="symbol", description="i18n:ports.symbol"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="value", type="ohlcv_data", description="i18n:ports.ohlcv_value", fields=HISTORICAL_VALUE_FIELDS),
        OutputPort(name="values", type="array", description="Every fetched series [{symbol, exchange, time_series: [...]}, ...] — use it when one run fetches several symbols (value holds one symbol only): {{ nodes.<id>.values.flatten('time_series') }} with row.symbol / row.exchange"),
        OutputPort(name="bar_unit", type="string", description="Resolved bar kind (second / minute / day / week / month)"),
        OutputPort(name="bar_size", type="integer", description="Resolved number of units per bar"),
        OutputPort(name="coverage", type="array", description="Per-symbol coverage [{symbol, exchange, requested_start, requested_end, served_first, served_last, pages, truncated, reason}] — honest continuation result when a requested range is only partly filled — truncated means we stopped early (max_pages / error / repeated cursor); no_earlier_data means LS simply has nothing before served_first (not an error)."),
    ]

    _version: ClassVar[str] = "2.0.0"
    _updated_at: ClassVar[str] = "2026-11-06"
    _change_note: ClassVar[Optional[str]] = (
        "Declares values (every series): with several symbols in one run, bind values.flatten('time_series') + row.symbol."
    )

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        from programgarden_core.nodes import history_bars
        return {
            "symbol": FieldSchema(
                name="symbol",
                type=FieldType.OBJECT,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.symbol",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"exchange": "CME", "symbol": "ESH26"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{exchange: str, symbol: str}",
                help_text="i18n:fields.OverseasFuturesHistoricalDataNode.symbol.help_text",
                object_schema=[
                    {"name": "exchange", "type": "STRING", "label": "i18n:fields.OverseasFuturesHistoricalDataNode.symbol.exchange", "required": True},
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.OverseasFuturesHistoricalDataNode.symbol.symbol", "required": True},
                ],
            ),
            "symbols": FieldSchema(
                name="symbols",
                type=FieldType.ARRAY,
                description="Symbol list [{exchange, symbol}] — manual literal list, used only when symbol (single) and upstream input are absent (an upstream array triggers per-item auto-iteration instead)",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=[{"exchange": "CME", "symbol": "ESH26"}],
                example_binding="{{ nodes.contract.symbols }}",
                bindable_sources=["FuturesContractNode.symbols", "WatchlistNode.symbols"],
                expected_type="[{exchange: str, symbol: str}]",
            ),
            "start_date": FieldSchema(
                name="start_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.start_date",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.start_date",
                default="{{ date.months_ago(3, format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-01-01",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.OverseasFuturesHistoricalDataNode.start_date.help_text",
            ),
            "end_date": FieldSchema(
                name="end_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.end_date",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.end_date",
                default="{{ date.today(format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-12-31",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.OverseasFuturesHistoricalDataNode.end_date.help_text",
            ),
            "bar_unit": FieldSchema(
                name="bar_unit",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.bar_unit",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.bar_unit",
                default=history_bars.UNIT_DAY,
                required=True,
                enum_values=history_bars.unit_enum_values(history_bars.PRODUCT_FUTURES),
                enum_labels=history_bars.unit_enum_labels(history_bars.PRODUCT_FUTURES),
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=history_bars.UNIT_DAY,
                expected_type="str",
            ),
            "bar_size": FieldSchema(
                name="bar_size",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.bar_size",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.bar_size",
                default=1,
                required=True,
                min_value=1,
                max_value=history_bars.MINUTE_SIZE_MAX[history_bars.PRODUCT_FUTURES],
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=1,
                expected_type="int",
            ),
            "max_pages": FieldSchema(
                name="max_pages",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.max_pages",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.max_pages",
                default=10,
                min_value=1,
                max_value=20,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=10,
                expected_type="int",
            ),
            "adjust": FieldSchema(
                name="adjust",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.OverseasFuturesHistoricalDataNode.adjust",
                description="i18n:fields.OverseasFuturesHistoricalDataNode.adjust.short",
                help_text="i18n:fields.OverseasFuturesHistoricalDataNode.adjust.detail",
                default=False,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
                example=False,
                expected_type="bool",
            ),
        }
