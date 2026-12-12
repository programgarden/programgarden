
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


class KoreaStockHistoricalDataNode(BaseNode):
    """
    국내주식 과거 데이터 조회 노드 (단일 종목)

    SplitNode와 함께 사용하여 개별 종목의 과거 OHLCV 데이터를 조회합니다.
    거래소: KRX (KOSPI, KOSDAQ)

    Item-based execution:
    - Input: symbol (단일 종목 {symbol})
    - Output: value (해당 종목의 과거 OHLCV 데이터)
    """

    type: Literal["KoreaStockHistoricalDataNode"] = "KoreaStockHistoricalDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.KoreaStockHistoricalDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.KOREA_STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    symbol: Optional[Dict[str, str]] = Field(
        default=None,
        description="Single symbol entry with symbol code (6-digit)",
    )
    symbols: Optional[List[Dict[str, str]]] = Field(
        default=None,
        description="Symbol list [{symbol}] — manual literal list; symbol (single) and upstream input take precedence",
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
        description="Units per bar. minute: 1..120 (LS t8452 makes the N-minute bar directly). day/week/month/year: 1.",
    )
    interval: Optional[str] = Field(
        default="1d",
        description="Deprecated legacy bar string (1d/1w/1M); accepted for saved workflows and normalized to bar_unit/bar_size. Set bar_unit/bar_size in new workflows.",
    )
    exchgubun: str = Field(
        default="K",
        description="Exchange division: K = KRX (Korea Exchange, default/recommended), U = unified (KRX + NXT), N = NXT (Nextrade).",
    )
    max_pages: int = Field(
        default=10,
        description="Max LS continuation pages per symbol (each ≤500 bars, TR TPS 1). Raise to reach further back (at most 20; validation refuses more); output coverage marks a bar truncated when the cap is hit.",
    )
    adjust: bool = Field(
        default=True,
        description="Apply adjusted prices (수정주가 적용)",
    )

    @classmethod
    def is_tool_enabled(cls) -> bool:
        return True

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Retrieve daily / weekly / monthly / yearly OHLCV history for a Korean domestic stock (KOSPI/KOSDAQ) for technical analysis or backtesting (bar_unit=day/week/month/year, bar_size=1)",
            "Retrieve N-minute bars of a Korean domestic stock (bar_unit=minute, bar_size=1..120; continuation paging fills the requested range)",
            "Feed historical candles into ConditionNode plugins (RSI, MACD, Bollinger, etc.) for domestic stock strategy evaluation",
            "Use `{{ date.ago(N, format='yyyymmdd') }}` for start_date to maintain a rolling lookback window",
        ],
        "when_not_to_use": [
            "For overseas stock historical data — use OverseasStockHistoricalDataNode",
            "For overseas futures history — use OverseasFuturesHistoricalDataNode",
            "When you only need the current quote snapshot — use KoreaStockMarketDataNode",
        ],
        "typical_scenarios": [
            "SplitNode.item → KoreaStockHistoricalDataNode → ConditionNode (RSI on domestic stock history)",
            "KoreaStockHistoricalDataNode.value → BacktestEngineNode (domestic stock strategy backtest)",
            "KoreaStockHistoricalDataNode.value → LineChartNode (domestic price history chart)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Returns time_series of OHLCV candles: [{date, open, high, low, close, volume}, ...] ordered oldest-first",
        "Set the bar with two fields: bar_unit (minute / day / week / month / year) and bar_size. minute reads LS t8452; day/week/month/year read LS t8451 with bar_size 1",
        "bar_unit=minute accepts any bar_size 1..120: LS t8452 makes the N-minute bar directly (e.g. 3, 5, 15 minutes) — no client-side bar merging. Bars restart at each session boundary, so a bar at a boundary can be shorter than bar_size. Bars outside the regular session can be present, so filter by the time part of `date` when a strategy needs the regular session (09:00-15:30). The time LS puts on a minute bar is the bar's END (a 60-minute bar stamped 10:00 covers 09:00-10:00), so the newest bar can still be forming — drop it before treating bars as closed",
        "exchgubun selects the exchange: K = KRX (default, recommended), U = unified (KRX + Nextrade), N = Nextrade only",
        "The requested start_date..end_date range is filled by LS continuation paging (each page up to 500 bars, one request per second); max_pages (at most 20) caps the pages per symbol and the output coverage reports truncated=true if the cap is hit first",
        "adjust=True (default) applies split/dividend-adjusted (수정주가) prices for accurate long-term analysis",
        "start_date / end_date accept YYYYMMDD strings or `{{ date.ago(N, format='yyyymmdd') }}` expressions",
        "is_tool_enabled=True — AI Agent can fetch domestic historical data for fundamental/technical analysis",
        "Symbol format: 6-digit KRX code (e.g., '005930') without exchange field",
        "The legacy single `interval` field (1d/1w/1M) is still accepted on saved workflows and normalized to bar_unit/bar_size",
        
        
        
        
        "The value port is one row object whose time_series lists bars of exactly {date, open, high, low, close, volume}; the values port is the array of such rows",
        "This ohlcv_data is not the realtime shape: a *RealMarketDataNode emits ohlcv_data as a symbol-keyed object of bar lists, although both are typed ohlcv_data",
        "A previous close is the close of the corresponding bar in time_series; a change cannot be computed from a single bar",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Binding `{{ nodes.historical.value }}` directly to ConditionNode data instead of `.time_series`",
            "reason": "The value port is a dict with a `time_series` key — plugins expect a plain list of candle dicts.",
            "alternative": "Bind `{{ nodes.historical.value.time_series }}` to the ConditionNode data field.",
        },
        {
            "pattern": "Setting bar_unit='minute' with bar_size 0 or above the supported maximum",
            "reason": "LS t8452 N-minute bars are bar_size 1..120 (above 120 minutes LS returns session blocks, not N-minute bars); out-of-range values are refused with a clear error, not silently downgraded to daily.",
            "alternative": "Use bar_size in 1..120 for minute bars; for live intraday data use KoreaStockRealMarketDataNode.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "60-day daily history for RSI on Samsung Electronics",
            "description": "Fetch 60 days of 005930 daily OHLCV data and compute RSI signal.",
            "workflow_snippet": {
                "id": "korea_stock_historical_rsi",
                "name": "KRX Historical RSI",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': '005930'}]},
                    {"id": "historical", "type": "KoreaStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(60, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "day", "bar_size": 1, "adjust": True},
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
                        "type": "broker_ls_korea_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "value.time_series: [{date, open, high, low, close, volume}, ...]. RSI ConditionNode emits oversold signal.",
        },
        {
            "title": "Weekly Bollinger Bands on KOSDAQ stock",
            "description": "Fetch 1-year weekly bars for a KOSDAQ stock and apply Bollinger Bands strategy.",
            "workflow_snippet": {
                "id": "korea_stock_historical_bollinger_weekly",
                "name": "KRX Weekly Bollinger",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': '247540'}]},
                    {"id": "historical", "type": "KoreaStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "start_date": "{{ date.ago(365, format='yyyymmdd') }}", "end_date": "{{ date.today(format='yyyymmdd') }}", "bar_unit": "week", "bar_size": 1, "adjust": True},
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
                        "type": "broker_ls_korea_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "Weekly OHLCV in time_series; Bollinger ConditionNode emits upper/lower band breach signal.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "The `symbol` field takes a single dict with only `symbol` key (6-digit KRX code, e.g., {\"symbol\": \"005930\"}). "
            "No exchange field needed. Set bar_unit (minute / day / week / month / year) and bar_size: day/week/month/year read LS t8451 with bar_size 1; "
            "minute reads LS t8452 with bar_size 1..120. exchgubun defaults to K (KRX); use U (unified) or N (Nextrade) to include Nextrade. "
            "Use adjust=True (default) for accurate long-term analysis with split/dividend-adjusted prices."
        ),
        "output_consumption": (
            "The `value` port emits {symbol, time_series: [{date, open, high, low, close, volume}, ...]}. "
            "Bind `{{ nodes.historical.value.time_series }}` to ConditionNode plugins."
        ),
        "common_combinations": [
            "SplitNode.item → KoreaStockHistoricalDataNode → ConditionNode (technical signal on domestic history)",
            "KoreaStockHistoricalDataNode.value → BacktestEngineNode (domestic stock backtest)",
            "KoreaStockHistoricalDataNode.value → LineChartNode (domestic price history chart)",
        ],
        "pitfalls": [
            "Per-symbol loop (`symbol: {{ item }}` over an upstream list): after the loop `value` is a LIST, one entry per symbol — a later `nodes.<id>.value.time_series` reads nothing. In a step that runs per symbol read `{{ item.time_series }}`; for every symbol at once read `{{ nodes.<id>.value.flatten('time_series') }}` with `{{ row.symbol }}`",
            "Several symbols in ONE run (a `symbols` list, no per-symbol loop upstream — e.g. `{{ nodes.account.held_symbols }}`): `value` holds one symbol only and is EMPTY with 2+ symbols. Bind `{{ nodes.<id>.values.flatten('time_series') }}` and read symbol/exchange per bar as `{{ row.symbol }}` / `{{ row.exchange }}` (works for 1..N symbols)",
            "`symbol: {{ item }}` / `{{ nodes.<split>.item }}` resolves only inside a per-symbol loop (auto-iterate over an upstream array, or a SplitNode branch). If the upstream array is empty for this run the node logs `No symbols to fetch` and returns an empty series — normal no-signal, not a defect. A `No symbols provided` WARNING means the symbol source is missing or the binding did not resolve",
            "Access time_series via `{{ nodes.historical.value.time_series }}` — the value port wraps the list in a dict",
            "Minute bars use bar_unit=minute with bar_size 1..120 (LS t8452); day/week/month/year use bar_size 1 (LS t8451)",
            "exchgubun defaults to K (KRX); only set U or N when the strategy specifically needs Nextrade data",
            "adjust=True is the default; set False only if you specifically need unadjusted prices",
        ],
    }

    _inputs: List[InputPort] = [
        InputPort(name="symbol", type="symbol", description="i18n:ports.symbol"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="value", type="ohlcv_data", description="i18n:ports.ohlcv_value", fields=HISTORICAL_VALUE_FIELDS),
        OutputPort(name="values", type="array", description="Every fetched series [{symbol, exchange, time_series: [...]}, ...] — use it when one run fetches several symbols (value holds one symbol only): {{ nodes.<id>.values.flatten('time_series') }} with row.symbol / row.exchange"),
        OutputPort(name="bar_unit", type="string", description="Resolved bar kind (minute / day / week / month / year)"),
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
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.symbol",
                description="i18n:fields.KoreaStockHistoricalDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"symbol": "005930"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{symbol: str}",
                help_text="i18n:fields.KoreaStockHistoricalDataNode.symbol.help_text",
                object_schema=[
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.KoreaStockHistoricalDataNode.symbol.symbol", "required": True},
                ],
            ),
            "symbols": FieldSchema(
                name="symbols",
                type=FieldType.ARRAY,
                description="Symbol list [{symbol}] — manual literal list, used only when symbol (single) and upstream input are absent (an upstream array triggers per-item auto-iteration instead)",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=[{"symbol": "005930"}],
                example_binding="{{ nodes.watchlist.symbols }}",
                bindable_sources=["WatchlistNode.symbols"],
                expected_type="[{symbol: str}]",
            ),
            "start_date": FieldSchema(
                name="start_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.start_date",
                description="i18n:fields.KoreaStockHistoricalDataNode.start_date",
                default="{{ date.months_ago(3, format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-01-01",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.KoreaStockHistoricalDataNode.start_date.help_text",
            ),
            "end_date": FieldSchema(
                name="end_date",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.end_date",
                description="i18n:fields.KoreaStockHistoricalDataNode.end_date",
                default="{{ date.today(format='yyyymmdd') }}",
                required=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example="2024-12-31",
                expected_type="str",
                ui_component=UIComponent.CUSTOM_DATE_PICKER,
                help_text="i18n:fields.KoreaStockHistoricalDataNode.end_date.help_text",
            ),
            "bar_unit": FieldSchema(
                name="bar_unit",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.bar_unit",
                description="i18n:fields.KoreaStockHistoricalDataNode.bar_unit",
                default=history_bars.UNIT_DAY,
                required=True,
                enum_values=history_bars.unit_enum_values(history_bars.PRODUCT_KOREA),
                enum_labels=history_bars.unit_enum_labels(history_bars.PRODUCT_KOREA),
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=history_bars.UNIT_DAY,
                expected_type="str",
            ),
            "bar_size": FieldSchema(
                name="bar_size",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.bar_size",
                description="i18n:fields.KoreaStockHistoricalDataNode.bar_size",
                default=1,
                required=True,
                min_value=1,
                max_value=history_bars.MINUTE_SIZE_MAX[history_bars.PRODUCT_KOREA],
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=1,
                expected_type="int",
            ),
            "exchgubun": FieldSchema(
                name="exchgubun",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.exchgubun",
                description="i18n:fields.KoreaStockHistoricalDataNode.exchgubun",
                default="K",
                enum_values=["K", "U", "N"],
                enum_labels={
                    "K": "i18n:enums.korea_exchange.K",
                    "U": "i18n:enums.korea_exchange.U",
                    "N": "i18n:enums.korea_exchange.N",
                },
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example="K",
                expected_type="str",
            ),
            "max_pages": FieldSchema(
                name="max_pages",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.max_pages",
                description="i18n:fields.KoreaStockHistoricalDataNode.max_pages",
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
                display_name="i18n:fieldNames.KoreaStockHistoricalDataNode.adjust",
                description="i18n:fields.KoreaStockHistoricalDataNode.adjust.short",
                help_text="i18n:fields.KoreaStockHistoricalDataNode.adjust.detail",
                default=True,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                ui_component=UIComponent.CHECKBOX,
            ),
        }
