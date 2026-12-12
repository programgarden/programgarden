
from typing import Any, Optional, List, Literal, Dict, ClassVar, TYPE_CHECKING
from pydantic import Field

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


class OverseasStockHistoricalDataNode(BaseNode):
    """
    해외주식 과거 데이터 조회 노드 (단일 종목)

    SplitNode와 함께 사용하여 개별 종목의 과거 OHLCV 데이터를 조회합니다.
    거래소: NYSE, NASDAQ, AMEX

    Item-based execution:
    - Input: symbol (단일 종목 {exchange, symbol})
    - Output: value (해당 종목의 과거 OHLCV 데이터)
    """

    type: Literal["OverseasStockHistoricalDataNode"] = "OverseasStockHistoricalDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasStockHistoricalDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.STOCK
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
        description="Start date (YYYY-MM-DD or {{ date.months_ago(N, format='yyyymmdd') }})",
    )
    end_date: str = Field(
        default="{{ date.today(format='yyyymmdd') }}",
        description="End date (YYYY-MM-DD or {{ date.today(format='yyyymmdd') }})",
    )
    bar_unit: Optional[str] = Field(
        default=None,
        description="Bar kind: minute, day, week, month, year. Takes precedence over the legacy `interval`.",
    )
    bar_size: Optional[int] = Field(
        default=None,
        description="Units per bar. minute: 1..720 (LS g3203 makes the N-minute bar directly). day/week/month/year: 1.",
    )
    interval: Optional[str] = Field(
        default="1d",
        description="Deprecated legacy bar string (1d/1w/1M/1Y/1m..60m); accepted for saved workflows and normalized to bar_unit/bar_size. Set bar_unit/bar_size in new workflows.",
    )
    max_pages: int = Field(
        default=10,
        description="Max LS continuation pages per symbol (each ≤500 bars, TR TPS 1). Raise to reach further back (at most 20; validation refuses more); output coverage marks a bar truncated when the cap is hit.",
    )
    adjust: bool = Field(
        default=False,
        description="Apply adjusted prices",
    )

    @classmethod
    def is_tool_enabled(cls) -> bool:
        return True

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Retrieve daily, weekly, monthly or yearly OHLCV history for a US-listed stock to compute technical indicators or run backtests (bar_unit=day/week/month/year, bar_size=1)",
            "Retrieve N-minute bars of a US-listed stock for an intraday indicator (bar_unit=minute, bar_size=1..720; continuation paging fills the requested range)",
            "Feed time-series data into ConditionNode plugins (RSI, MACD, Bollinger, etc.) that require a `data` list of candles",
            "Use `{{ date.ago(N, format='yyyymmdd') }}` for start_date to get a rolling lookback window without hardcoding dates",
        ],
        "when_not_to_use": [
            "For overseas futures historical data — use OverseasFuturesHistoricalDataNode",
            "For Korean domestic stock history — use KoreaStockHistoricalDataNode",
            "When you only need the latest quote snapshot — use OverseasStockMarketDataNode",
        ],
        "typical_scenarios": [
            "SplitNode.item → OverseasStockHistoricalDataNode → ConditionNode (RSI/MACD on time-series)",
            "OverseasStockHistoricalDataNode.value → BacktestEngineNode (strategy backtesting)",
            "WatchlistNode → SplitNode → OverseasStockHistoricalDataNode → ConditionNode → OverseasStockNewOrderNode",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Returns a list of OHLCV candles in `value.time_series`: [{date, open, high, low, close, volume}, ...]",
        "Set the bar with two fields: bar_unit (minute / day / week / month / year) and bar_size (a number). minute reads LS g3203; day/week/month/year read LS g3204 with bar_size 1",
        "bar_unit=minute accepts any bar_size 1..720: LS g3203 makes the N-minute bar directly (e.g. bar_size 2 = 2-minute bars, 45 = 45-minute bars) — no client-side bar merging",
        "The requested start_date..end_date range is filled by LS continuation paging (each page up to 500 bars, one request per second). max_pages (at most 20) caps the pages per symbol; if the cap is hit before start_date, the output coverage reports truncated=true with a reason",
        "A minute bar's date is YYYYMMDDHHMMSS in the exchange's local time as LS labels it; pre-market, after-hours and overnight-session bars are included as LS returns them. The time LS puts on a minute bar is the bar's END (a 60-minute bar stamped 10:00 covers 09:00-10:00), so the newest bar can still be forming — drop it before treating bars as closed",
        "The legacy single `interval` field (1d/1w/1M/1Y/1m..60m) is still accepted on saved workflows and normalized to bar_unit/bar_size; author new workflows with bar_unit/bar_size",
        "start_date / end_date accept YYYYMMDD strings or expression namespace calls: `{{ date.ago(30, format='yyyymmdd') }}`",
        "adjust=True applies split/dividend-adjusted prices for accurate long-term backtesting",
        "is_tool_enabled=True — AI Agent can fetch historical data autonomously for technical analysis",
        "Item-based execution: pair with SplitNode to fetch history for each symbol in a watchlist",
        
        
        
        
        "The value port is one row object whose time_series lists bars of exactly {date, open, high, low, close, volume}; the values port is the array of such rows",
        "This ohlcv_data is not the realtime shape: a *RealMarketDataNode emits ohlcv_data as a symbol-keyed object of bar lists, although both are typed ohlcv_data",
        "A previous close is the close of the corresponding bar in time_series; a change cannot be computed from a single bar",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Using a fixed hardcoded start_date string like '20200101' without using the date namespace",
            "reason": "The lookback window becomes stale over time and will fetch unnecessarily large datasets as time passes.",
            "alternative": "Use `{{ date.ago(90, format='yyyymmdd') }}` for a rolling 90-day window that stays current.",
        },
        {
            "pattern": "Binding the full value output to a ConditionNode `data` field without accessing `.time_series`",
            "reason": "Most plugins expect a flat list of OHLCV dicts. The value port is a dict with a `time_series` key.",
            "alternative": "Bind `{{ nodes.historical.value.time_series }}` to the ConditionNode's data field.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "30-day daily history for RSI signal",
            "description": "Fetch 30 days of AAPL daily OHLCV data and pass the time_series to RSI ConditionNode.",
            "workflow_snippet": {
                "id": "overseas_stock_historical_rsi",
                "name": "Historical RSI Signal",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'AAPL', 'exchange': 'NASDAQ'}]},
                    {"id": "historical", "type": "OverseasStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(30, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "day", "bar_size": 1, "adjust": False},
                    {"id": "condition", "type": "ConditionNode", "plugin": "RSI", "items": {"from": "{{ item.time_series }}", "extract": {"symbol": "{{ item.symbol }}", "exchange": "{{ item.exchange }}", "date": "{{ row.date }}", "close": "{{ row.close }}"}}, "fields": {"period": 14, "threshold": 30, "direction": "below"}},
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
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "value port: {symbol, exchange, time_series: [{date, open, high, low, close, volume}, ...]}. RSI is computed from time_series.",
        },
        {
            "title": "15-minute bars for an intraday RSI",
            "description": "Fetch 15-minute bars of NVDA (bar_unit=minute, bar_size=15 → LS g3203, continuation paging over the requested range) and compute RSI on them. Bar dates are YYYYMMDDHHMMSS in exchange local time and include extended-hours bars.",
            "workflow_snippet": {
                "id": "overseas_stock_minute_rsi",
                "name": "Minute-bar RSI Signal",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {"id": "split", "type": "SplitNode", "array": [{"symbol": "NVDA", "exchange": "NASDAQ"}]},
                    {"id": "historical", "type": "OverseasStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(5, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "minute", "bar_size": 15},
                    {"id": "condition", "type": "ConditionNode", "plugin": "RSI", "items": {"from": "{{ item.time_series }}", "extract": {"symbol": "{{ item.symbol }}", "exchange": "{{ item.exchange }}", "date": "{{ row.date }}", "close": "{{ row.close }}"}}, "fields": {"period": 14, "threshold": 30, "direction": "below"}},
                    {"id": "split_results", "type": "AggregateNode", "mode": "collect"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "historical"},
                    {"from": "broker", "to": "historical"},
                    {"from": "historical", "to": "condition"},
                    {"from": "condition", "to": "split_results"},
                ],
                "credentials": [
                    {
                        "credential_id": "broker_cred",
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "value port: {symbol, exchange, time_series: [{date: 'YYYYMMDDHHMMSS', open, high, low, close, volume}, ...]} oldest first. RSI is computed from the 15-minute closes.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "The `symbol` field takes a single {exchange, symbol} dict — bind to `{{ nodes.split.item }}` in a per-symbol loop. "
            "start_date / end_date accept 'YYYYMMDD' strings or `{{ date.ago(N, format='yyyymmdd') }}` expressions. "
            "Set bar_unit (minute / day / week / month / year) and bar_size: day/week/month/year read LS g3204 with bar_size 1; "
            "minute reads LS g3203 with bar_size 1..720 (date = YYYYMMDDHHMMSS exchange local time). Continuation paging fills the "
            "requested range up to max_pages (default 10) pages of ≤500 bars each."
        ),
        "output_consumption": (
            "The `value` port emits a dict: {symbol, exchange, time_series: [{date, open, high, low, close, volume}, ...]}. "
            "Bind `{{ nodes.historical.value.time_series }}` to ConditionNode's `data` field. "
            "The list is ordered oldest-first (ascending by date)."
        ),
        "common_combinations": [
            "SplitNode.item → OverseasStockHistoricalDataNode → ConditionNode (technical indicator on history)",
            "OverseasStockHistoricalDataNode.value → BacktestEngineNode (strategy simulation)",
            "OverseasStockHistoricalDataNode.value → BenchmarkCompareNode (benchmark comparison)",
            "OverseasStockHistoricalDataNode.value → LineChartNode (price chart display)",
        ],
        "pitfalls": [
            "Per-symbol loop (`symbol: {{ item }}` over an upstream list): after the loop `value` is a LIST, one entry per symbol — a later `nodes.<id>.value.time_series` reads nothing. In a step that runs per symbol read `{{ item.time_series }}`; for every symbol at once read `{{ nodes.<id>.value.flatten('time_series') }}` with `{{ row.symbol }}`",
            "Several symbols in ONE run (a `symbols` list, no per-symbol loop upstream — e.g. `{{ nodes.account.held_symbols }}`): `value` holds one symbol only and is EMPTY with 2+ symbols. Bind `{{ nodes.<id>.values.flatten('time_series') }}` and read symbol/exchange per bar as `{{ row.symbol }}` / `{{ row.exchange }}` (works for 1..N symbols)",
            "`symbol: {{ item }}` / `{{ nodes.<split>.item }}` resolves only inside a per-symbol loop (auto-iterate over an upstream array, or a SplitNode branch). If the upstream array is empty for this run the node logs `No symbols to fetch` and returns an empty series — normal no-signal, not a defect. A `No symbols provided` WARNING means the symbol source is missing or the binding did not resolve",
            "Access time_series via `{{ nodes.historical.value.time_series }}` — the value port is a dict, not a plain list",
            "Minute bars use bar_unit=minute with bar_size 1..720 (e.g. 2, 3, 15, 45) — not an '1h' string and not bar_size 0; daily bars are never a substitute for an intraday strategy",
            "Minute bars include every session LS returns: pre-market, after-hours and the overnight session from 20:00 local time of the previous day (a Sunday date can appear); the regular session is 09:30-16:00 exchange local time, so filter by the time part of `date` when a strategy needs the regular session only",
            "`adjust` has no effect on minute bars: LS g3203 has no adjusted-price option, minute bars are the prices as traded",
            "adjust=False (default) returns unadjusted prices; set True when comparing long-term price levels across splits",
            "Continuation paging fills start_date..end_date (TR TPS 1, so a long minute range takes several seconds). If max_pages is reached first, the coverage port reports truncated=true with a reason; raise max_pages (at most 20) to go further back",
        ],
    }

    _inputs: List[InputPort] = [
        InputPort(name="symbol", type="symbol", description="i18n:ports.symbol"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(
            name="value",
            type="ohlcv_data",
            description="i18n:ports.ohlcv_value",
            fields=HISTORICAL_VALUE_FIELDS,
            example=[
                {
                    "symbol": "AAPL",
                    "exchange": "NASDAQ",
                    "time_series": [
                        {"date": "20260412", "open": 184.50, "high": 187.00, "low": 184.00, "close": 186.10, "volume": 11_222_333},
                        {"date": "20260413", "open": 186.10, "high": 188.20, "low": 185.50, "close": 187.45, "volume": 12_345_678},
                    ],
                },
            ],
        ),
        OutputPort(
            name="values",
            type="array",
            description="Every fetched series [{symbol, exchange, time_series: [...]}, ...] — use it when one run fetches several symbols (value holds one symbol only): {{ nodes.<id>.values.flatten('time_series') }} with row.symbol / row.exchange",
        ),
        OutputPort(
            name="symbols",
            type="array",
            description="Flat list of fetched symbol strings",
        ),
        OutputPort(
            name="period",
            type="string",
            description="Date range string formatted as 'YYYYMMDD~YYYYMMDD'",
        ),
        OutputPort(
            name="interval",
            type="string",
            description="Canonical bar string echo (e.g. 1d, 1w, 1M, 1Y, 2m, 15m)",
        ),
        OutputPort(
            name="bar_unit",
            type="string",
            description="Resolved bar kind (minute / day / week / month / year)",
        ),
        OutputPort(
            name="bar_size",
            type="integer",
            description="Resolved number of units per bar",
        ),
        OutputPort(
            name="coverage",
            type="array",
            description="Per-symbol coverage [{symbol, exchange, requested_start, requested_end, served_first, served_last, pages, truncated, reason}] — honest continuation result when a requested range is only partly filled — truncated means we stopped early (max_pages / error / repeated cursor); no_earlier_data means LS simply has nothing before served_first (not an error).",
        ),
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
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.symbol",
                description="i18n:fields.OverseasStockHistoricalDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"exchange": "NASDAQ", "symbol": "AAPL"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{exchange: str, symbol: str}",
                help_text="i18n:fields.OverseasStockHistoricalDataNode.symbol.help_text",
                object_schema=[
                    {"name": "exchange", "type": "STRING", "label": "i18n:fields.OverseasStockHistoricalDataNode.symbol.exchange", "required": True},
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.OverseasStockHistoricalDataNode.symbol.symbol", "required": True},
                ],
            ),
            "symbols": FieldSchema(
                name="symbols",
                type=FieldType.ARRAY,
                description="Symbol list [{exchange, symbol}] — manual literal list, used only when symbol (single) and upstream input are absent (an upstream array triggers per-item auto-iteration instead)",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=[{"exchange": "NASDAQ", "symbol": "AAPL"}],
                example_binding="{{ nodes.watchlist.symbols }}",
                bindable_sources=["WatchlistNode.symbols"],
                expected_type="[{exchange: str, symbol: str}]",
            ),
            "start_date": FieldSchema(
                name="start_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.start_date",
                description="i18n:fields.OverseasStockHistoricalDataNode.start_date",
                default="{{ date.months_ago(3, format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-01-01",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.OverseasStockHistoricalDataNode.start_date.help_text",
            ),
            "end_date": FieldSchema(
                name="end_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.end_date",
                description="i18n:fields.OverseasStockHistoricalDataNode.end_date",
                default="{{ date.today(format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-12-31",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.OverseasStockHistoricalDataNode.end_date.help_text",
            ),
            "bar_unit": FieldSchema(
                name="bar_unit",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.bar_unit",
                description="i18n:fields.OverseasStockHistoricalDataNode.bar_unit",
                default=history_bars.UNIT_DAY,
                required=True,
                enum_values=history_bars.unit_enum_values(history_bars.PRODUCT_STOCK),
                enum_labels=history_bars.unit_enum_labels(history_bars.PRODUCT_STOCK),
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=history_bars.UNIT_DAY,
                expected_type="str",
            ),
            "bar_size": FieldSchema(
                name="bar_size",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.bar_size",
                description="i18n:fields.OverseasStockHistoricalDataNode.bar_size",
                default=1,
                required=True,
                min_value=1,
                max_value=history_bars.MINUTE_SIZE_MAX[history_bars.PRODUCT_STOCK],
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=1,
                expected_type="int",
            ),
            "max_pages": FieldSchema(
                name="max_pages",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.max_pages",
                description="i18n:fields.OverseasStockHistoricalDataNode.max_pages",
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
                display_name="i18n:fieldNames.OverseasStockHistoricalDataNode.adjust",
                description="i18n:fields.OverseasStockHistoricalDataNode.adjust.short",
                help_text="i18n:fields.OverseasStockHistoricalDataNode.adjust.detail",
                default=False,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                ui_component=UIComponent.CHECKBOX,
                example=True,
            ),
        }
