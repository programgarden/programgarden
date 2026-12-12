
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
    KOREA_STOCK_REAL_BALANCE_FIELDS,
    OHLCV_DATA_FIELDS,
    ORDER_EVENT_FIELDS,
    ORDER_LIST_FIELDS,
    KOREA_STOCK_REAL_POSITION_FIELDS,
    SYMBOL_LIST_FIELDS,
)


class KoreaStockRealMarketDataNode(BaseNode):
    """
    국내주식 현재가 노드 (구 실시간 시세 노드 — 타입 이름은 저장된 워크플로우 호환을 위해 유지)

    현재가를 고정 속도로 조회해 오늘의 봉을 갱신합니다: every 3 s, up to 50 symbols in one call (LS t8407).
    종목별 실시간 체결 스트림은 쓰지 않습니다. 거래소: KOSPI, KOSDAQ
    """

    type: Literal["KoreaStockRealMarketDataNode"] = "KoreaStockRealMarketDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.KoreaStockRealMarketDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.KOREA_STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Watch the live Korean domestic stock price for intraday strategies: the current price is checked every 3 s, up to 50 symbols in one call (LS t8407)",
            "Feed price updates into ConditionNode for continuous signal evaluation (downstream re-runs when a price changes, at most once per second per node)",
            "Use stay_connected=True so the price checks keep running across workflow execution cycles"
        ],
        "when_not_to_use": [
            "For US stock prices — use OverseasStockRealMarketDataNode",
            "For overseas futures prices — use OverseasFuturesRealMarketDataNode",
            "When bars over days are enough — use KoreaStockHistoricalDataNode",
            "When per-trade (tick-by-tick) data is required — this node checks the current price; it does not stream individual trades",
            "Directly connected to an order or AI node without ThrottleNode — every price change would trigger downstream execution"
        ],
        "typical_scenarios": [
            "KoreaStockRealMarketDataNode → ThrottleNode → ConditionNode → KoreaStockNewOrderNode (price-driven strategy)",
            "KoreaStockRealMarketDataNode → ThrottleNode → AIAgentNode (periodic AI analysis on live prices)",
            "KoreaStockRealMarketDataNode → CandlestickChartNode (live chart display)"
        ]
    }
    _features: ClassVar[List[str]] = [
        "Checks the current price every 3 s, up to 50 symbols in one call (LS t8407) — up to 50 symbols refresh every 3 s; no per-symbol live trade stream",
        "ohlcv_data 포트가 오늘의 봉(시가·고가·저가·현재가·누적 거래량)을 내보낸다 (data 포트는 같은 객체의 별칭)",
        "Checks run during the regular KRX session only; outside it no calls are made and the last bar stays",
        "Downstream nodes re-run only when a watched price changes, merged to at most one event per second per node",
        "Item-based execution: one symbol per SplitNode branch; several branches share one checker per product",
        "A host may cap the number of distinct symbols per product (no cap by default); held symbols are always watched and never counted, and other symbols beyond the cap are left out in selection order and named in one run-log line. The run still starts",
        "Symbols the account already holds never count against the cap",
        "If prices stop arriving for more than a minute during market hours, one notice is sent and one more when they return; prices are never invented",
        
        
        
        
        "As an event source it emits market_data events; on each event only nodes downstream of it re-run, while upstream startup snapshots stay retained"
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Wiring KoreaStockRealMarketDataNode directly to KoreaStockNewOrderNode without ThrottleNode",
            "reason": "Every price change triggers an order attempt. The executor's rate-limit guard will raise a connection error at validation time.",
            "alternative": "Insert ThrottleNode between the price node and any order or AI node to control the firing rate."
        },
        {
            "pattern": "Setting stay_connected=False in a long-running price strategy",
            "reason": "With stay_connected=False the price checks do not keep running, so no prices arrive.",
            "alternative": "Leave stay_connected=True (default)."
        }
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Samsung Electronics live price checks with ThrottleNode",
            "description": "Check the 005930 price every 3 s, throttle to 60 seconds, then evaluate RSI condition.",
            "workflow_snippet": {
                "id": "korea_stock_real_market_data_throttle",
                "name": "KRX Live Tick Strategy",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': '005930'}]},
                    {"id": "real", "type": "KoreaStockRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
                    {"id": "throttle", "type": "ThrottleNode", "interval_seconds": 60},
                    {"id": "historical", "type": "KoreaStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "period": "1d", "start_date": "20260301", "end_date": "20260401"},
                    {
                        "id": "condition",
                        "type": "ConditionNode",
                        "plugin": "RSI",
                        "items": {
                            "from": "{{ nodes.historical.value.time_series }}",
                            "extract": {
                                "symbol": "{{ nodes.historical.value.symbol }}",
                                "exchange": "{{ nodes.historical.value.exchange }}",
                                "date": "{{ row.date }}",
                                "close": "{{ row.close }}",
                            },
                        },
                        "fields": {"period": 14, "threshold": 30, "direction": "below"},
                    },
                    {"id": "display", "type": "TableDisplayNode", "title": "RSI oversold", "data": "{{ nodes.condition.passed_symbols }}"},
                {'id': 'split_results', 'type': 'AggregateNode', 'mode': 'collect'}],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "real"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "throttle"},
                    {"from": "split", "to": "historical"},
                    {"from": "throttle", "to": "condition"},
                    {"from": "historical", "to": "condition"},
                    {"from": "condition", "to": "display"},
                {'from': 'display', 'to': 'split_results'}],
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
            "expected_output": "005930 price updates are throttled to at most once per 60s; each throttled update re-triggers the RSI(14) condition over the historical daily bars. condition.passed_symbols lists 005930 when its latest RSI < 30, rendered by the table.",
        },
        {
            "title": "Live candlestick chart for KOSDAQ stock",
            "description": "Check a KOSDAQ stock's price every 3 s and render a live candlestick chart.",
            "workflow_snippet": {
                "id": "korea_stock_real_market_data_chart",
                "name": "KRX Live Chart",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': '247540'}]},
                    {"id": "real", "type": "KoreaStockRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
                    {"id": "chart", "type": "CandlestickChartNode", "data": "{{ nodes.real.ohlcv_data }}"},
                {'id': 'split_results', 'type': 'AggregateNode', 'mode': 'collect'}],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "real"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "chart"},
                {'from': 'chart', 'to': 'split_results'}],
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
            "expected_output": "ohlcv_data rendered as live candlestick chart in CandlestickChartNode, updating on each price change.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "The `symbol` field takes a single dict with only `symbol` key (6-digit KRX code, e.g., {\"symbol\": \"005930\"}). "
            "No exchange field. Set stay_connected=True (default) for continuous realtime strategies. "
            "Use KoreaStockBrokerNode as the upstream broker."
        ),
        "output_consumption": (
            "`ohlcv_data` 와 `data` 는 **같은 객체**다 — `data` 는 별칭이다. "
            "(예전 문서는 `data` 가 bid/ask 를 담은 raw tick dict 이라고 했지만, 그 값을 만드는 코드는 "
            "아무도 호출하지 않는 죽은 코드였다. 런타임에 bid/ask/current_price/change_percent 는 없다.) "
            "값의 모양: {\"AAPL\": [{date, open, high, low, close, volume}, ...]} — 종목코드로 키를 잡은 dict 이고, "
            "봉 한 줄에는 exchange/symbol/timestamp 가 없다. "
            "ALWAYS insert ThrottleNode before any order or AI node downstream."
        ),
        "common_combinations": [
            "KoreaStockRealMarketDataNode → ThrottleNode → ConditionNode → KoreaStockNewOrderNode (live domestic trading)",
            "KoreaStockRealMarketDataNode → CandlestickChartNode (live KRX chart)",
            "KoreaStockRealMarketDataNode → ThrottleNode → AIAgentNode (periodic live analysis)",
        ],
        "pitfalls": [
            "Never connect directly to an order or AI node — always insert ThrottleNode to prevent execution on every price change",
            "KoreaStock does not support paper trading — all strategies use a live LS Securities session",
            "Symbol field must not include exchange key — use {\"symbol\": \"005930\"} only",
        ],
    }

    stay_connected: bool = Field(
        default=True,
        description="Keep the current-price checks running between flow executions.",
    )
    symbol: Optional[Dict[str, str]] = Field(
        default=None,
        description="Single symbol entry with symbol code (6-digit)",
    )

    _inputs: List[InputPort] = [
        InputPort(name="symbol", type="symbol", description="i18n:ports.symbol"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="ohlcv_data", type="ohlcv_data", description="i18n:ports.ohlcv_data", fields=OHLCV_DATA_FIELDS),
        OutputPort(name="data", type="ohlcv_data", description="i18n:ports.market_data_full", fields=OHLCV_DATA_FIELDS),
        OutputPort(name="symbols", type="symbol_list", description="i18n:ports.symbols", fields=SYMBOL_LIST_FIELDS),
    ]

    _version: ClassVar[str] = "2.0.0"
    _updated_at: ClassVar[str] = "2026-11-11"
    _change_note: ClassVar[Optional[str]] = (
        "Checks the current price at a fixed speed instead of a trade stream; same ports."
    )

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "symbol": FieldSchema(
                name="symbol",
                type=FieldType.OBJECT,
                display_name="i18n:fieldNames.KoreaStockRealMarketDataNode.symbol",
                description="i18n:fields.KoreaStockRealMarketDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"symbol": "005930"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{symbol: str}",
                help_text="i18n:fields.KoreaStockRealMarketDataNode.symbol.help_text",
                object_schema=[
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.KoreaStockRealMarketDataNode.symbol.symbol", "required": True},
                ],
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.KoreaStockRealMarketDataNode.stay_connected",
                description="i18n:fields.KoreaStockRealMarketDataNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
        }


class KoreaStockRealAccountNode(BaseNode):
    """
    국내주식 실시간 계좌 정보 노드

    국내주식 보유종목, 잔고, 미체결, 실시간 손익을 제공합니다.
    수수료율 설정으로 정확한 손익 계산을 지원합니다.
    세율은 market(KOSPI/KOSDAQ)에 따라 자동 결정됩니다.
    """

    type: Literal["KoreaStockRealAccountNode"] = "KoreaStockRealAccountNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.KoreaStockRealAccountNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.KOREA_STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Maintain a continuously updated view of Korea domestic stock held positions, balance, and open orders (re-read every sync_interval_sec and after the account's order notices)",
            "Feed live domestic position data into realtime trailing stop or risk management nodes",
            "Prefer over KoreaStockAccountNode when the workflow is a long-running realtime loop",
        ],
        "when_not_to_use": [
            "For one-shot scheduled queries — use the lighter KoreaStockAccountNode (REST, no WebSocket overhead)",
            "For overseas stock realtime account — use OverseasStockRealAccountNode",
            "For overseas futures realtime account — use OverseasFuturesRealAccountNode",
        ],
        "typical_scenarios": [
            "Start → KoreaStockBrokerNode → KoreaStockRealAccountNode → ThrottleNode → ConditionNode (realtime stop-loss)",
            "KoreaStockRealAccountNode.positions → PortfolioNode (live KRW risk aggregation)",
            "KoreaStockRealAccountNode.held_symbols → KoreaStockRealMarketDataNode (realtime mark-to-market)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Provides four output ports: held_symbols, balance (KRW), open_orders, and positions. In current-price mode (the default) they are re-read every sync_interval_sec (default 30 s; a saved 60 counts as 30; minimum 10 s) and 2-3 s after the account's fill / modify / cancel notices, which arrive over the LS order WebSocket. Prices inside the holdings do not move between re-reads, so a holdings stop-loss reacts at that interval, not per tick",
        "market field (KOSPI/KOSDAQ) drives automatic tax rate selection for accurate net P&L calculation",
        "stay_connected=True keeps the subscription alive; commission_rate configurable to match your LS account plan",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Connecting KoreaStockRealAccountNode directly to order nodes without ThrottleNode",
            "reason": "Each account update (every re-read, and every holdings tick in stream mode) triggers the full downstream DAG; without throttling order nodes can fire on every update, creating unintended trades.",
            "alternative": "Insert ThrottleNode (interval_sec=5, mode=latest) between KoreaStockRealAccountNode and any order or condition node.",
        },
        {
            "pattern": "Setting commission_rate=0 in production for Korea stocks",
            "reason": "Zero commission overstates P&L and can lead to incorrect risk signals and premature strategy triggers.",
            "alternative": "Set commission_rate to match your LS account plan (default 0.015% for Korea stocks).",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Realtime Korea stock account monitor",
            "description": "Subscribe to live Korea stock account updates and display positions every 10 seconds.",
            "workflow_snippet": {
                "id": "korea-stock-real-account-display",
                "name": "Realtime Korea Stock Account Monitor",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {"id": "real_account", "type": "KoreaStockRealAccountNode", "stay_connected": True, "commission_rate": 0.015, "market": "KOSPI"},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 10, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Live KR Positions", "data": "{{ nodes.throttle.data }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real_account"},
                    {"from": "real_account", "to": "throttle"},
                    {"from": "throttle", "to": "display"},
                ],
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
            "expected_output": "Throttled every 10s: positions list with live KRW P&L, balance with cash and orderable amount.",
        },
        {
            "title": "Realtime trailing stop for Korea stocks",
            "description": 'Monitor live positions and trigger a stop-loss sell when drawdown exceeds threshold. Component demonstration only: add validated signal, account/pending, sizing, session and persistent duplicate-submission guards before live trading.',
            "workflow_snippet": {
                "id": "korea-stock-real-trailing-stop",
                "name": "Korea Stock Realtime Trailing Stop",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {"id": "real_account", "type": "KoreaStockRealAccountNode", "stay_connected": True, "market": "KOSPI"},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 5, "pass_first": True},
                    {"id": "condition", "type": "ConditionNode", "plugin": "StopLoss", "positions": "{{ nodes.real_account.positions }}", "fields": {"threshold_pct": -3.0}},
                    {'id': 'order', 'type': 'KoreaStockNewOrderNode', 'side': 'sell', 'order_type': 'market', 'order': {'symbol': '{{ item.symbol }}', 'quantity': '{{ item.quantity }}'}},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real_account"},
                    {"from": "real_account", "to": "throttle"},
                    {"from": "throttle", "to": "condition"},
                    {"from": "condition", "to": "order"},
                ],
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
            "expected_output": "When StopLoss signals a stop: KoreaStockNewOrderNode fires a market sell for each affected domestic position.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Korea stock broker connection is auto-injected from the upstream KoreaStockBrokerNode. Set market=KOSPI or KOSDAQ for correct tax rate; set commission_rate to match your account plan.",
        "output_consumption": "Four ports: held_symbols (array), balance (KRW object), open_orders (array), positions (array). All array ports auto-iterate; insert ThrottleNode before strategy logic to control frequency.",
        "common_combinations": [
            "KoreaStockRealAccountNode → ThrottleNode → ConditionNode (realtime strategy gate)",
            "KoreaStockRealAccountNode.positions → PortfolioNode (KRW risk aggregation)",
            "KoreaStockRealAccountNode.held_symbols → SplitNode → KoreaStockRealMarketDataNode",
        ],
        "pitfalls": [
            "Without ThrottleNode every WebSocket tick triggers the full downstream DAG — always throttle before expensive nodes",
            "market must match the stocks you hold (KOSPI vs KOSDAQ) as it affects transaction tax rate and P&L accuracy",
        ],
    }

    stay_connected: bool = Field(
        default=True,
        description="Keep WebSocket connection alive between flow executions.",
    )
    sync_interval_sec: int = Field(
        default=30, description="REST API sync interval (seconds)"
    )
    commission_rate: float = Field(
        default=0.015,
        description="국내주식 매매 수수료율 (%). LS증권 기본 0.015%"
    )
    market: str = Field(
        default="KOSPI",
        description="시장 구분 (KOSPI/KOSDAQ). 세율 자동 결정에 사용",
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = [
        OutputPort(name="held_symbols", type="symbol_list", description="i18n:ports.held_symbols", fields=SYMBOL_LIST_FIELDS),
        OutputPort(name="balance", type="balance_data", description="i18n:ports.balance", fields=KOREA_STOCK_REAL_BALANCE_FIELDS),
        OutputPort(name="open_orders", type="order_list", description="i18n:ports.open_orders", fields=ORDER_LIST_FIELDS),
        OutputPort(name="positions", type="position_data", description="i18n:ports.positions", fields=KOREA_STOCK_REAL_POSITION_FIELDS),
    ]

    _version: ClassVar[str] = "1.0.0"
    _updated_at: ClassVar[str] = "2026-05-19"
    _change_note: ClassVar[Optional[str]] = None

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "commission_rate": FieldSchema(
                name="commission_rate",
                type=FieldType.NUMBER,
                description="i18n:fields.KoreaStockRealAccountNode.commission_rate",
                default=0.015,
                min_value=0,
                max_value=5,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=0.015,
                example_binding="{{ nodes.config.commission_rate }}",
                expected_type="float",
            ),
            "market": FieldSchema(
                name="market",
                type=FieldType.ENUM,
                description="i18n:fields.KoreaStockRealAccountNode.market",
                default="KOSPI",
                enum_values=["KOSPI", "KOSDAQ"],
                enum_labels={
                    "KOSPI": "i18n:enums.kr_market.KOSPI",
                    "KOSDAQ": "i18n:enums.kr_market.KOSDAQ",
                },
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.KoreaStockRealAccountNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
            "sync_interval_sec": FieldSchema(
                name="sync_interval_sec",
                type=FieldType.INTEGER,
                description="i18n:fields.KoreaStockRealAccountNode.sync_interval_sec",
                default=30,
                min_value=10,
                max_value=3600,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=30,
                expected_type="int",
            ),
        }


class KoreaStockRealOrderEventNode(BaseNode):
    """
    국내주식 실시간 주문 이벤트 노드

    국내주식 주문 체결/거부/취소 이벤트를 실시간으로 수신합니다.
    이벤트 필터: all, SC0(접수), SC1(체결), SC2(정정), SC3(취소확인), SC4(거부)
    """

    type: Literal["KoreaStockRealOrderEventNode"] = "KoreaStockRealOrderEventNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.KoreaStockRealOrderEventNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.KOREA_STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "React immediately to Korea stock fill events (SC1) to update P&L tracking or trigger follow-up orders",
            "Monitor order acceptance (SC0) or rejection (SC4) for domestic stock error recovery",
            "Build event-driven domestic stock strategies that respond to order state transitions without polling",
        ],
        "when_not_to_use": [
            "For a one-shot snapshot of current open orders — use KoreaStockOpenOrdersNode (REST)",
            "For overseas stock order events — use OverseasStockRealOrderEventNode",
            "For overseas futures order events — use OverseasFuturesRealOrderEventNode",
        ],
        "typical_scenarios": [
            "KoreaStockRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode (domestic fill log)",
            "KoreaStockRealOrderEventNode.rejected → TelegramNode (rejection alert)",
            "KoreaStockRealOrderEventNode.filled → ConditionNode (verify fill then adjust hedge)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Emits five event ports: accepted, filled, modified, cancelled, rejected — each fires on the corresponding SC event code",
        "event_filter supports SC0–SC4 individually or 'all' for every Korea stock order event type",
        "Runs persistently with stay_connected=True; events arrive via WebSocket push without polling",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Placing a new order directly on the `filled` port without symbol validation",
            "reason": "All fills for any domestic order fire on the `filled` port; unconditional new orders chain indefinitely.",
            "alternative": "Add a ConditionNode or IfNode that checks `item.symbol == target_symbol` before any follow-up order.",
        },
        {
            "pattern": "Using KoreaStockRealOrderEventNode with a non-Korea broker upstream",
            "reason": "SC event codes are specific to the Korea stock WebSocket stream; an overseas broker cannot provide them.",
            "alternative": "Always wire KoreaStockBrokerNode → KoreaStockRealOrderEventNode via a main edge.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Korea stock fill event display",
            "description": "Subscribe to SC1 fill events and log each confirmed domestic trade.",
            "workflow_snippet": {
                "id": "korea-stock-real-order-event-display",
                "name": "Korea Stock Fill Event Display",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {"id": "order_event", "type": "KoreaStockRealOrderEventNode", "event_filter": "SC1", "stay_connected": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "KR Fill Events", "data": "{{ nodes.order_event.filled }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "display"},
                ],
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
            "expected_output": "On each SC1 fill: filled port emits {order_id, symbol, side, quantity, price, fill_time}; TableDisplayNode logs each trade.",
        },
        {
            "title": "Korea stock rejection alert via Telegram",
            "description": "Send a Telegram notification whenever a domestic stock order is rejected.",
            "workflow_snippet": {
                "id": "korea-stock-order-rejection-alert",
                "name": "Korea Stock Order Rejection Alert",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "KoreaStockBrokerNode", "credential_id": "broker_cred"},
                    {"id": "order_event", "type": "KoreaStockRealOrderEventNode", "event_filter": "SC4", "stay_connected": True},
                    {"id": "telegram", "type": "TelegramNode", "credential_id": "tg_cred", "message": "KR order rejected: {{ nodes.order_event.rejected.symbol }} {{ nodes.order_event.rejected.order_id }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "telegram"},
                ],
                "credentials": [
                    {
                        "credential_id": "broker_cred",
                        "type": "broker_ls_korea_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    },
                    {
                        "credential_id": "tg_cred",
                        "type": "telegram_bot",
                        "data": [
                            {"key": "bot_token", "value": "", "type": "password", "label": "Bot Token"},
                            {"key": "chat_id", "value": "", "type": "text", "label": "Chat ID"},
                        ],
                    },
                ],
            },
            "expected_output": "On each SC4 rejection event: TelegramNode sends the rejection alert with symbol and order_id.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Korea stock broker connection is auto-injected from the upstream KoreaStockBrokerNode. Set event_filter to a specific SC code or 'all'.",
        "output_consumption": "Five ports (accepted, filled, modified, cancelled, rejected) each fire independently on the corresponding broker event. Wire each port to its own downstream node chain as needed.",
        "common_combinations": [
            "KoreaStockRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode",
            "KoreaStockRealOrderEventNode.rejected → TelegramNode (alert)",
            "KoreaStockRealOrderEventNode.filled → ConditionNode (P&L check → hedge)",
        ],
        "pitfalls": [
            "All five ports fire independently; avoid wiring all ports to the same heavy downstream node without filtering",
            "Real trading only — KoreaStockBrokerNode does not support paper_trading mode; no mock order events are generated",
        ],
    }

    event_filter: str = Field(
        default="all",
        description="i18n:fields.KoreaStockRealOrderEventNode.event_filter"
    )
    stay_connected: bool = Field(
        default=True,
        description="i18n:fields.KoreaStockRealOrderEventNode.stay_connected"
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = [
        OutputPort(name="accepted", type="order_event", description="i18n:ports.accepted", fields=ORDER_EVENT_FIELDS),
        OutputPort(name="filled", type="order_event", description="i18n:ports.filled", fields=ORDER_EVENT_FIELDS),
        OutputPort(name="modified", type="order_event", description="i18n:ports.modified", fields=ORDER_EVENT_FIELDS),
        OutputPort(name="cancelled", type="order_event", description="i18n:ports.cancelled", fields=ORDER_EVENT_FIELDS),
        OutputPort(name="rejected", type="order_event", description="i18n:ports.rejected", fields=ORDER_EVENT_FIELDS),
    ]

    _version: ClassVar[str] = "1.0.0"
    _updated_at: ClassVar[str] = "2026-05-19"
    _change_note: ClassVar[Optional[str]] = None

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "event_filter": FieldSchema(
                name="event_filter",
                type=FieldType.ENUM,
                description="i18n:fields.KoreaStockRealOrderEventNode.event_filter",
                default="all",
                enum_values=["all", "SC0", "SC1", "SC2", "SC3", "SC4"],
                enum_labels={
                    "all": "i18n:enums.event_filter.all",
                    "SC0": "i18n:enums.event_filter.SC0",
                    "SC1": "i18n:enums.event_filter.SC1",
                    "SC2": "i18n:enums.event_filter.SC2",
                    "SC3": "i18n:enums.event_filter.SC3",
                    "SC4": "i18n:enums.event_filter.SC4",
                },
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.KoreaStockRealOrderEventNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
        }
