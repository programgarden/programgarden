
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
    OVERSEAS_STOCK_REAL_BALANCE_FIELDS,
    OHLCV_DATA_FIELDS,
    ORDER_EVENT_FIELDS,
    ORDER_LIST_FIELDS,
    OVERSEAS_STOCK_HELD_SYMBOL_FIELDS,
    OVERSEAS_STOCK_REAL_POSITION_FIELDS,
    SYMBOL_LIST_FIELDS,
    PRICE_DATA_FIELDS,
)


class OverseasStockRealMarketDataNode(BaseNode):
    """
    해외주식 현재가 노드 (구 실시간 시세 노드 — 타입 이름은 저장된 워크플로우 호환을 위해 유지)

    현재가를 고정 속도로 조회해 오늘의 봉을 갱신합니다: every 1 s, one symbol per call in turn (LS g3101, 1 call/s).
    종목별 실시간 체결 스트림은 쓰지 않습니다. 거래소: NASDAQ, NYSE, AMEX
    """

    type: Literal["OverseasStockRealMarketDataNode"] = "OverseasStockRealMarketDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasStockRealMarketDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Watch the live US stock price for intraday strategies: the current price is checked every 1 s, one symbol per call in turn (LS g3101, 1 call/s)",
            "Feed price updates into ConditionNode for continuous signal evaluation (downstream re-runs when a price changes, at most once per second per node)",
            "Use stay_connected=True so the price checks keep running across workflow execution cycles"
        ],
        "when_not_to_use": [
            "For overseas futures prices — use OverseasFuturesRealMarketDataNode",
            "For Korean domestic prices — use KoreaStockRealMarketDataNode",
            "When bars over days are enough — use OverseasStockHistoricalDataNode",
            "When per-trade (tick-by-tick) data is required — this node checks the current price; it does not stream individual trades",
            "Directly connected to an order or AI node without ThrottleNode — every price change would trigger downstream execution"
        ],
        "typical_scenarios": [
            "OverseasStockRealMarketDataNode → ThrottleNode → ConditionNode → OverseasStockNewOrderNode (price-driven strategy)",
            "OverseasStockRealMarketDataNode → ThrottleNode → AIAgentNode (periodic AI analysis on live prices)",
            "OverseasStockRealMarketDataNode → CandlestickChartNode (live chart display)"
        ]
    }
    _features: ClassVar[List[str]] = [
        "Checks the current price every 1 s, one symbol per call in turn (LS g3101, 1 call/s) — with 1.05 s between calls, 15 symbols refresh in about 16 s and 50 in about 53 s; no per-symbol live trade stream",
        "ohlcv_data 포트가 오늘의 봉(시가·고가·저가·현재가·누적 거래량)을 내보낸다 (data 포트는 같은 객체의 별칭)",
        "Checks run during the regular US session only; outside it no calls are made and the last bar stays",
        "Downstream nodes re-run only when a watched price changes, merged to at most one event per second per node",
        "Item-based execution: one symbol per SplitNode branch; several branches share one checker per product",
        "A host may cap the number of distinct symbols per product (no cap by default); held symbols are always watched and never counted, and other symbols beyond the cap are left out in selection order and named in one run-log line. The run still starts",
        "Symbols the account already holds never count against the cap",
        "If prices stop arriving for more than a minute during market hours, one notice is sent and one more when they return; prices are never invented",
        
        
        
        
        "As an event source it emits market_data events; on each event only nodes downstream of it re-run, while upstream startup snapshots stay retained"
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Wiring OverseasStockRealMarketDataNode directly to OverseasStockNewOrderNode without ThrottleNode",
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
            "title": "Live price checks with ThrottleNode and condition check",
            "description": "Check the AAPL price every 1 s, throttle to 60-second intervals, then evaluate a price condition.",
            "workflow_snippet": {
                "id": "overseas_stock_real_market_data_throttle",
                "name": "Live Tick Strategy",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'AAPL', 'exchange': 'NASDAQ'}]},
                    {"id": "real", "type": "OverseasStockRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
                    {"id": "throttle", "type": "ThrottleNode", "interval_seconds": 60},
                    {"id": "historical", "type": "OverseasStockHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "period": "1d", "start_date": "20260301", "end_date": "20260401"},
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
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "Price updates are throttled to at most once per 60s; each throttled update re-triggers the RSI(14) condition over the historical daily bars. condition.passed_symbols lists AAPL when its latest RSI < 30, rendered by the table.",
        },
        {
            "title": "Live candlestick chart display",
            "description": "Check the MSFT price continuously and render a live candlestick chart.",
            "workflow_snippet": {
                "id": "overseas_stock_real_market_data_chart",
                "name": "Live Chart",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'MSFT', 'exchange': 'NASDAQ'}]},
                    {"id": "real", "type": "OverseasStockRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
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
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "ohlcv_data is rendered in CandlestickChartNode as a live chart that updates on each price change.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "The `symbol` field takes a single {exchange, symbol} dict — bind to `{{ nodes.split.item }}` when setting up per-symbol subscriptions. "
            "Supported exchanges: NASDAQ, NYSE, AMEX. "
            "Set stay_connected=True (default) so the price checks keep running."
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
            "OverseasStockRealMarketDataNode → ThrottleNode → ConditionNode → OverseasStockNewOrderNode (live trading)",
            "OverseasStockRealMarketDataNode → CandlestickChartNode (live chart)",
            "OverseasStockRealMarketDataNode → ThrottleNode → AIAgentNode (periodic live analysis)",
        ],
        "pitfalls": [
            "Never connect directly to an order or AI node — always insert ThrottleNode to prevent execution on every price change",
            "stay_connected=False stops the price checks — use True for live strategies",
            "The price is the current price at each check, not every individual trade; order book depth is not available via this node",
        ],
    }

    stay_connected: bool = Field(
        default=True,
        description="Keep the current-price checks running between flow executions.",
    )
    symbol: Optional[Dict[str, str]] = Field(
        default=None,
        description="Single symbol entry with exchange and symbol code",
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
                display_name="i18n:fieldNames.OverseasStockRealMarketDataNode.symbol",
                description="i18n:fields.OverseasStockRealMarketDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"exchange": "NASDAQ", "symbol": "AAPL"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{exchange: str, symbol: str}",
                help_text="i18n:fields.OverseasStockRealMarketDataNode.symbol.help_text",
                object_schema=[
                    {"name": "exchange", "type": "STRING", "label": "i18n:fields.OverseasStockRealMarketDataNode.symbol.exchange", "required": True},
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.OverseasStockRealMarketDataNode.symbol.symbol", "required": True},
                ],
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.OverseasStockRealMarketDataNode.stay_connected",
                description="i18n:fields.OverseasStockRealMarketDataNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
        }


class OverseasStockRealAccountNode(BaseNode):
    """
    해외주식 실시간 계좌 정보 노드

    해외주식 보유종목, 잔고, 미체결, 실시간 손익을 제공합니다.
    수수료율/세금율 설정으로 정확한 손익 계산을 지원합니다.
    """

    type: Literal["OverseasStockRealAccountNode"] = "OverseasStockRealAccountNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.OverseasStockRealAccountNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Maintain a continuously updated view of overseas stock held positions, balance, and open orders (re-read every sync_interval_sec and after the account's order notices)",
            "Feed live position data into realtime strategy nodes for trailing stop or risk management",
            "Prefer over OverseasStockAccountNode when the workflow is a long-running realtime loop",
        ],
        "when_not_to_use": [
            "For one-shot scheduled queries — use the lighter OverseasStockAccountNode (REST, no WebSocket overhead)",
            "For overseas futures realtime account — use OverseasFuturesRealAccountNode",
            "For Korea stock realtime account — use KoreaStockRealAccountNode",
        ],
        "typical_scenarios": [
            "Start → OverseasStockBrokerNode → OverseasStockRealAccountNode → ThrottleNode → ConditionNode (realtime trailing stop)",
            "OverseasStockRealAccountNode.positions → PortfolioNode (live risk aggregation)",
            "OverseasStockRealAccountNode.held_symbols → OverseasStockRealMarketDataNode (realtime mark-to-market)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Provides four output ports: held_symbols, balance (with P&L), open_orders, and positions. In current-price mode (the default) they are re-read every sync_interval_sec (default 30 s; a saved 60 counts as 30; minimum 10 s) and 2-3 s after the account's fill / modify / cancel notices, which arrive over the LS order WebSocket. Prices inside the holdings do not move between re-reads, so a holdings stop-loss reacts at that interval, not per tick",
        "Configurable commission_rate and tax_rate for accurate net P&L calculation per position",
        "stay_connected=True keeps the WebSocket alive across execution cycles; sync_interval_sec controls REST REST-sync frequency",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Connecting OverseasStockRealAccountNode directly to heavy compute nodes without ThrottleNode",
            "reason": "Each account update (every re-read, and every holdings tick in stream mode) triggers downstream execution; without throttling the condition/order nodes run at that frequency and can exhaust API limits.",
            "alternative": "Insert a ThrottleNode (e.g., interval_sec=5, mode=latest) between RealAccountNode and any downstream logic node.",
        },
        {
            "pattern": "Using the positions port to drive per-symbol ordering without auto-iterate awareness",
            "reason": "positions is an array; downstream order nodes auto-iterate per item, which can create duplicate orders for every position on each tick.",
            "alternative": "Filter positions via FieldMappingNode or ConditionNode first; ensure only the target position triggers the order path.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Realtime account monitor with throttle",
            "description": "Subscribe to live overseas stock account updates and display balance every 10 seconds.",
            "workflow_snippet": {
                "id": "stock-real-account-display",
                "name": "Realtime Stock Account Monitor",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {"id": "real_account", "type": "OverseasStockRealAccountNode", "stay_connected": True, "commission_rate": 0.25},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 10, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Live Positions", "data": "{{ nodes.throttle.data }}"},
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
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "Throttled every 10s: positions list with live P&L, balance with total equity and orderable cash.",
        },
        {
            "title": "Realtime trailing stop using live positions",
            "description": 'Feed live positions into a ConditionNode to trigger a stop-loss order when drawdown exceeds threshold. Component demonstration only: add validated signal, account/pending, sizing, session and persistent duplicate-submission guards before live trading.',
            "workflow_snippet": {
                "id": "stock-real-account-trailing-stop",
                "name": "Realtime Trailing Stop",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {"id": "real_account", "type": "OverseasStockRealAccountNode", "stay_connected": True},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 5, "pass_first": True},
                    {"id": "condition", "type": "ConditionNode", "plugin": "StopLoss", "positions": "{{ nodes.real_account.positions }}", "fields": {"threshold_pct": -3.0}},
                    {'id': 'order', 'type': 'OverseasStockNewOrderNode', 'side': 'sell', 'order_type': 'market', 'order': {'symbol': '{{ item.symbol }}', 'exchange': '{{ item.exchange }}', 'quantity': '{{ item.quantity }}'}},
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
                        "type": "broker_ls_overseas_stock",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "When StopLoss plugin signals a stop, NewOrderNode fires a market sell for each affected position.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Broker connection is auto-injected by the executor from the upstream OverseasStockBrokerNode. Configure commission_rate and tax_rate to match your LS account plan.",
        "output_consumption": "Four ports: held_symbols (array), balance (object), open_orders (array), positions (array). All array ports auto-iterate downstream; insert ThrottleNode before strategy logic to control frequency.",
        "common_combinations": [
            "OverseasStockRealAccountNode → ThrottleNode → ConditionNode (realtime strategy gate)",
            "OverseasStockRealAccountNode.positions → PortfolioNode (risk aggregation)",
            "OverseasStockRealAccountNode.held_symbols → SplitNode → OverseasStockRealMarketDataNode",
        ],
        "pitfalls": [
            "Without ThrottleNode every WebSocket tick triggers the full downstream DAG — always throttle before heavy nodes",
            "commission_rate and tax_rate default to LS standard rates; verify these match your actual account settings for accurate P&L",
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
        default=0.25,
        description="해외주식 매매 수수료율 (%). LS증권 기본 0.25%"
    )
    tax_rate: float = Field(
        default=0.0,
        description="해외주식 거래세율 (%). 미국 0%, 홍콩 0.1%, 일본 0%"
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = [
        OutputPort(name="held_symbols", type="symbol_list", description="i18n:ports.held_symbols", fields=OVERSEAS_STOCK_HELD_SYMBOL_FIELDS),
        OutputPort(name="balance", type="balance_data", description="i18n:ports.balance", fields=OVERSEAS_STOCK_REAL_BALANCE_FIELDS),
        OutputPort(name="open_orders", type="order_list", description="i18n:ports.open_orders", fields=ORDER_LIST_FIELDS),
        OutputPort(name="positions", type="position_data", description="i18n:ports.positions", fields=OVERSEAS_STOCK_REAL_POSITION_FIELDS),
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
                description="i18n:fields.OverseasStockRealAccountNode.commission_rate",
                default=0.25,
                min_value=0,
                max_value=5,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=0.25,
                example_binding="{{ nodes.config.commission_rate }}",
                expected_type="float",
            ),
            "tax_rate": FieldSchema(
                name="tax_rate",
                type=FieldType.NUMBER,
                description="i18n:fields.OverseasStockRealAccountNode.tax_rate",
                default=0.0,
                min_value=0,
                max_value=1,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=0.0,
                example_binding="{{ nodes.config.tax_rate }}",
                expected_type="float",
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.OverseasStockRealAccountNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
            "sync_interval_sec": FieldSchema(
                name="sync_interval_sec",
                type=FieldType.INTEGER,
                description="i18n:fields.OverseasStockRealAccountNode.sync_interval_sec",
                default=30,
                min_value=10,
                max_value=3600,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=30,
                expected_type="int",
            ),
        }


class OverseasStockRealOrderEventNode(BaseNode):
    """
    해외주식 실시간 주문 이벤트 노드

    해외주식 주문 체결/거부/취소 이벤트를 실시간으로 수신합니다.
    이벤트 필터: all, AS0(접수), AS1(체결), AS2(정정), AS3(취소확인), AS4(거부)
    """

    type: Literal["OverseasStockRealOrderEventNode"] = "OverseasStockRealOrderEventNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.OverseasStockRealOrderEventNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.STOCK
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "React immediately to fill events (AS1) to update internal P&L tracking or trigger follow-up orders",
            "Monitor order acceptance (AS0) or rejection (AS4) to handle broker error recovery logic",
            "Build event-driven workflows that respond to order state transitions without polling",
        ],
        "when_not_to_use": [
            "For a one-shot snapshot of current open orders — use OverseasStockOpenOrdersNode (REST)",
            "For overseas futures order events — use OverseasFuturesRealOrderEventNode",
            "For Korea domestic stock order events — use KoreaStockRealOrderEventNode",
        ],
        "typical_scenarios": [
            "OverseasStockRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode (fill confirmation log)",
            "OverseasStockRealOrderEventNode.rejected → TelegramNode (rejection alert)",
            "OverseasStockRealOrderEventNode.filled → ConditionNode (verify fill then place hedge)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Emits five event ports: accepted, filled, modified, cancelled, rejected — each fires independently on its corresponding broker event",
        "event_filter field lets you subscribe to a specific AS code (AS0–AS4) or all events at once",
        "Runs persistently with stay_connected=True; no polling — events arrive via WebSocket push",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Placing an order node directly on the `filled` port without checking symbol match",
            "reason": "All fills for any order fire on the `filled` port; wiring a new order directly can create an unintended chain of orders for every fill.",
            "alternative": "Add a ConditionNode or IfNode on the filled port that checks `item.symbol == target_symbol` before placing the follow-up order.",
        },
        {
            "pattern": "Using OverseasStockRealOrderEventNode without an upstream broker in the DAG",
            "reason": "The node subscribes to the account-level WebSocket stream which requires an authenticated LS session from the broker node.",
            "alternative": "Always wire OverseasStockBrokerNode → OverseasStockRealOrderEventNode via a main edge.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Fill event display",
            "description": "Subscribe to fill events and display each confirmed trade in a table.",
            "workflow_snippet": {
                "id": "stock-real-order-event-display",
                "name": "Stock Fill Event Display",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {"id": "order_event", "type": "OverseasStockRealOrderEventNode", "event_filter": "AS1", "stay_connected": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Fill Events", "data": "{{ nodes.order_event.filled }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "display"},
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
            "expected_output": "On each fill: filled port emits {order_id, symbol, exchange, side, quantity, price, fill_time}; TableDisplayNode logs the event.",
        },
        {
            "title": "Rejection alert via Telegram",
            "description": "Send a Telegram notification whenever an overseas stock order is rejected.",
            "workflow_snippet": {
                "id": "stock-order-rejection-alert",
                "name": "Stock Order Rejection Alert",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasStockBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {"id": "order_event", "type": "OverseasStockRealOrderEventNode", "event_filter": "AS4", "stay_connected": True},
                    {"id": "telegram", "type": "TelegramNode", "credential_id": "tg_cred", "message": "Order rejected: {{ nodes.order_event.rejected.symbol }} {{ nodes.order_event.rejected.order_id }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "telegram"},
                ],
                "credentials": [
                    {
                        "credential_id": "broker_cred",
                        "type": "broker_ls_overseas_stock",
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
            "expected_output": "On each AS4 rejection event: TelegramNode sends the order rejection message with symbol and order_id.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Broker connection is auto-injected by the executor. Set event_filter to a specific AS code to receive only one event type, or 'all' for every transition.",
        "output_consumption": "Five ports (accepted, filled, modified, cancelled, rejected) each fire independently when the corresponding broker event arrives. Wire each port to its own downstream node chain as needed.",
        "common_combinations": [
            "OverseasStockRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode",
            "OverseasStockRealOrderEventNode.rejected → TelegramNode (alert)",
            "OverseasStockRealOrderEventNode.filled → ConditionNode (PnL check) → follow-up order",
        ],
        "pitfalls": [
            "All five ports are independent — connecting multiple ports to the same heavy downstream chain may cause concurrent executions per fill",
            "event_filter='all' is the default but can produce noise; scope to a specific AS code when only one event type is relevant",
        ],
    }

    event_filter: str = Field(
        default="all",
        description="i18n:fields.OverseasStockRealOrderEventNode.event_filter"
    )
    stay_connected: bool = Field(
        default=True,
        description="i18n:fields.OverseasStockRealOrderEventNode.stay_connected"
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
                description="i18n:fields.OverseasStockRealOrderEventNode.event_filter",
                default="all",
                enum_values=["all", "AS0", "AS1", "AS2", "AS3", "AS4"],
                enum_labels={
                    "all": "i18n:enums.event_filter.all",
                    "AS0": "i18n:enums.event_filter.AS0",
                    "AS1": "i18n:enums.event_filter.AS1",
                    "AS2": "i18n:enums.event_filter.AS2",
                    "AS3": "i18n:enums.event_filter.AS3",
                    "AS4": "i18n:enums.event_filter.AS4"
                },
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.OverseasStockRealOrderEventNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
        }
