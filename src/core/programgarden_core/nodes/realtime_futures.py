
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
    OVERSEAS_FUTURES_REAL_BALANCE_FIELDS,
    OHLCV_DATA_FIELDS,
    ORDER_EVENT_FIELDS,
    ORDER_LIST_FIELDS,
    OVERSEAS_FUTURES_REAL_POSITION_FIELDS,
    SYMBOL_LIST_FIELDS,
    PRICE_DATA_FIELDS,
    OVERSEAS_FUTURES_TRADE_FIELDS,
    OVERSEAS_FUTURES_ORDERBOOK_FIELDS,
)


class OverseasFuturesRealMarketDataNode(BaseNode):
    """
    해외선물 현재가 노드 (구 실시간 시세 노드 — 타입 이름은 저장된 워크플로우 호환을 위해 유지)

    현재가를 고정 속도로 조회해 오늘의 봉을 갱신합니다: once per second (LS o3105 for one symbol, o3127 for several in one call).
    종목별 실시간 체결 스트림은 쓰지 않습니다. 거래소: CME, EUREX, SGX, HKEX
    """

    type: Literal["OverseasFuturesRealMarketDataNode"] = "OverseasFuturesRealMarketDataNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasFuturesRealMarketDataNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Watch the live overseas futures price for intraday strategies: the current price is checked once per second (LS o3105 for one symbol, o3127 for several in one call)",
            "Feed price updates into ConditionNode for continuous signal evaluation (downstream re-runs when a price changes, at most once per second per node)",
            "Use stay_connected=True so the price checks keep running across workflow execution cycles"
        ],
        "when_not_to_use": [
            "For US stock prices — use OverseasStockRealMarketDataNode",
            "For Korean domestic prices — use KoreaStockRealMarketDataNode",
            "When bars over days are enough — use OverseasFuturesHistoricalDataNode",
            "When per-trade (tick-by-tick) data is required — this node checks the current price; it does not stream individual trades",
            "Directly connected to an order or AI node without ThrottleNode — every price change would trigger downstream execution"
        ],
        "typical_scenarios": [
            "OverseasFuturesRealMarketDataNode → ThrottleNode → ConditionNode → OverseasFuturesNewOrderNode (price-driven strategy)",
            "OverseasFuturesRealMarketDataNode → ThrottleNode → AIAgentNode (periodic AI analysis on live prices)",
            "OverseasFuturesRealMarketDataNode → CandlestickChartNode (live chart display)"
        ]
    }
    _features: ClassVar[List[str]] = [
        "Checks the current price once per second (LS o3105 for one symbol, o3127 for several in one call) — up to 8 symbols refresh every second; no per-symbol live trade stream",
        "ohlcv_data 포트가 오늘의 봉(시가·고가·저가·현재가·누적 거래량)을 내보낸다 (data 포트는 같은 객체의 별칭)",
        "Checks run on weekdays (closed from Friday 17:00 to Sunday 17:00 Chicago time); outside it no calls are made and the last bar stays",
        "Downstream nodes re-run only when a watched price changes, merged to at most one event per second per node",
        "Item-based execution: one symbol per SplitNode branch; several branches share one checker per product",
        "A host may cap the number of distinct symbols per product (no cap by default); held symbols are always watched and never counted, and other symbols beyond the cap are left out in selection order and named in one run-log line. The run still starts",
        "Symbols the account already holds never count against the cap",
        "If prices stop arriving for more than a minute during market hours, one notice is sent and one more when they return; prices are never invented",
        
        
        
        
        "As an event source it emits market_data events; on each event only nodes downstream of it re-run, while upstream startup snapshots stay retained",
        
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Wiring OverseasFuturesRealMarketDataNode directly to OverseasFuturesNewOrderNode without ThrottleNode",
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
            "title": "E-mini S&P live price checks with ThrottleNode",
            "description": "Check the ESH26 price every second, throttle to 60 seconds, evaluate a MACD condition.",
            "workflow_snippet": {
                "id": "overseas_futures_real_market_data_throttle",
                "name": "Futures Live Tick Strategy",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'ESH26', 'exchange': 'CME'}]},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
                    {"id": "throttle", "type": "ThrottleNode", "interval_seconds": 60},
                    {"id": "historical", "type": "OverseasFuturesHistoricalDataNode", "symbol": "{{ nodes.split.item }}", "period": "1d", "start_date": "20260101", "end_date": "20260301"},
                    {
                        "id": "condition",
                        "type": "ConditionNode",
                        "plugin": "MACD",
                        "items": {
                            "from": "{{ nodes.historical.value.time_series }}",
                            "extract": {
                                "symbol": "{{ nodes.historical.value.symbol }}",
                                "exchange": "{{ nodes.historical.value.exchange }}",
                                "date": "{{ row.date }}",
                                "close": "{{ row.close }}",
                            },
                        },
                        "fields": {"fast": 12, "slow": 26, "signal": 9, "direction": "bullish_cross"},
                    },
                    {"id": "display", "type": "TableDisplayNode", "title": "MACD bullish cross", "data": "{{ nodes.condition.passed_symbols }}"},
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
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "ESH26 price updates are throttled to at most once per 60s; each throttled update re-triggers the MACD condition over the historical daily bars. condition.passed_symbols lists ESH26 on a bullish MACD cross, rendered by the table.",
        },
        {
            "title": "HKEX mini-futures live chart",
            "description": "Check the MHIH26 price every second and render a live candlestick chart.",
            "workflow_snippet": {
                "id": "overseas_futures_real_market_data_chart",
                "name": "HKEX Live Chart",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "broker_cred", "paper_trading": False},
                    {'id': 'split', 'type': 'SplitNode', 'array': [{'symbol': 'MHIH26', 'exchange': 'HKEX'}]},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True},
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
                        "type": "broker_ls_overseas_futures",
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
            "The `symbol` field takes a single {exchange, symbol} dict. Bind to `{{ nodes.split.item }}`. "
            "Supported exchanges: CME, EUREX, SGX, HKEX. Symbol must include contract month (e.g., ESH26). "
            "Use OverseasFuturesBrokerNode as the upstream broker."
        ),
        "output_consumption": (
            "`ohlcv_data` 와 `data` 는 **같은 객체**다 — `data` 는 별칭이다. "
            "(예전 문서는 `data` 가 bid/ask 를 담은 raw tick dict 이라고 했지만, 그 값을 만드는 코드는 "
            "아무도 호출하지 않는 죽은 코드였다. 런타임에 bid/ask/current_price/change_percent 는 없다.) "
            "값의 모양: {\"AAPL\": [{date, open, high, low, close, volume}, ...]} — 종목코드로 키를 잡은 dict 이고, "
            "봉 한 줄에는 exchange/symbol/timestamp 가 없다. "
            "`trades` 포트는 건별 체결 배열이다 — 한 틱당 한 건(price/quantity(trdq)/side/side_basis/session_date/observed_at). "
            "side 는 LS 체결구분(cgubun) 기준이지 확정 매수/매도 주도가 아니다. 이 포트를 OverseasFuturesOrderFlowNode 로 보내 "
            "CVD·큰 체결·풋프린트·볼륨프로파일을 만든다. include_orderbook=True 로 켜면 `orderbook` 포트(5단계 호가 스냅샷)가 추가된다. "
            "ALWAYS insert ThrottleNode before any order or AI node downstream."
        ),
        "common_combinations": [
            "OverseasFuturesRealMarketDataNode → ThrottleNode → ConditionNode → OverseasFuturesNewOrderNode (live futures trading)",
            "OverseasFuturesRealMarketDataNode → CandlestickChartNode (live chart)",
            "OverseasFuturesRealMarketDataNode → ThrottleNode → AIAgentNode (periodic live analysis)",
        ],
        "pitfalls": [
            "Never connect directly to an order or AI node — always insert ThrottleNode to prevent execution on every price change",
            "Contract symbols expire quarterly — update symbol (e.g., ESH26 → ESM26) at roll date",
            "stay_connected=False stops the price checks — use True for live strategies",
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
    include_orderbook: bool = Field(
        default=False,
        description=(
            "Not used with current-price checks (the `orderbook` port stays empty)."
        ),
    )

    _inputs: List[InputPort] = [
        InputPort(name="symbol", type="symbol", description="i18n:ports.symbol"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="ohlcv_data", type="ohlcv_data", description="i18n:ports.ohlcv_data", fields=OHLCV_DATA_FIELDS),
        OutputPort(name="data", type="ohlcv_data", description="i18n:ports.market_data_full", fields=OHLCV_DATA_FIELDS),
        OutputPort(name="symbols", type="symbol_list", description="i18n:ports.symbols", fields=SYMBOL_LIST_FIELDS),
        OutputPort(name="trades", type="trade_list", description="i18n:ports.futures_trades", fields=OVERSEAS_FUTURES_TRADE_FIELDS),
        OutputPort(name="orderbook", type="orderbook", description="i18n:ports.futures_orderbook", fields=OVERSEAS_FUTURES_ORDERBOOK_FIELDS),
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
                display_name="i18n:fieldNames.OverseasFuturesRealMarketDataNode.symbol",
                description="i18n:fields.OverseasFuturesRealMarketDataNode.symbol",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example={"exchange": "CME", "symbol": "ESH26"},
                example_binding="{{ nodes.split.item }}",
                bindable_sources=[
                    "SplitNode.item",
                ],
                expected_type="{exchange: str, symbol: str}",
                help_text="i18n:fields.OverseasFuturesRealMarketDataNode.symbol.help_text",
                object_schema=[
                    {"name": "exchange", "type": "STRING", "label": "i18n:fields.OverseasFuturesRealMarketDataNode.symbol.exchange", "required": True},
                    {"name": "symbol", "type": "STRING", "label": "i18n:fields.OverseasFuturesRealMarketDataNode.symbol.symbol", "required": True},
                ],
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.OverseasFuturesRealMarketDataNode.stay_connected",
                description="i18n:fields.OverseasFuturesRealMarketDataNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "include_orderbook": FieldSchema(
                name="include_orderbook",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.OverseasFuturesRealMarketDataNode.include_orderbook",
                description="i18n:fields.OverseasFuturesRealMarketDataNode.include_orderbook",
                default=False,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
        }


class OverseasFuturesRealAccountNode(BaseNode):
    """
    해외선물 실시간 계좌 정보 노드

    해외선물 보유종목, 잔고, 미체결, 실시간 손익을 제공합니다.
    계약당 수수료 설정으로 정확한 손익 계산을 지원합니다.
    """

    type: Literal["OverseasFuturesRealAccountNode"] = "OverseasFuturesRealAccountNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.OverseasFuturesRealAccountNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Maintain a continuously updated view of overseas futures held positions, balance, and open orders (re-read every sync_interval_sec and after the account's order notices)",
            "Feed live futures position data into realtime risk management or trailing stop logic",
            "Prefer over OverseasFuturesAccountNode when the workflow is a long-running realtime loop",
        ],
        "when_not_to_use": [
            "For one-shot scheduled queries — use the lighter OverseasFuturesAccountNode (REST, no WebSocket overhead)",
            "For overseas stock realtime account — use OverseasStockRealAccountNode",
            "For Korea stock realtime account — use KoreaStockRealAccountNode",
        ],
        "typical_scenarios": [
            "Start → OverseasFuturesBrokerNode → OverseasFuturesRealAccountNode → ThrottleNode → ConditionNode (realtime margin guard)",
            "OverseasFuturesRealAccountNode.positions → PortfolioNode (live risk aggregation)",
            "OverseasFuturesRealAccountNode.held_symbols → OverseasFuturesRealMarketDataNode (live mark-to-market)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Provides four output ports: held_symbols, balance (with margin details), open_orders, and positions. In current-price mode (the default) they are re-read every sync_interval_sec (default 30 s; a saved 60 counts as 30; minimum 10 s) and 2-3 s after the account's fill / modify / cancel notices, which arrive over the LS order WebSocket. Prices inside the holdings do not move between re-reads, so a holdings stop-loss reacts at that interval, not per tick",
        "Configurable futures_fee_per_contract for accurate per-contract net P&L calculation",
        "stay_connected=True keeps the subscription alive; sync_interval_sec controls REST REST-sync cadence",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Connecting OverseasFuturesRealAccountNode directly to order nodes without ThrottleNode",
            "reason": "Each account update (every re-read, and every holdings tick in stream mode) triggers downstream execution; without throttling order nodes can fire at that frequency, creating unintended positions.",
            "alternative": "Insert ThrottleNode (interval_sec=5, mode=latest) between RealAccountNode and any order or condition node.",
        },
        {
            "pattern": "Using futures_fee_per_contract=0 in production",
            "reason": "Setting fee to zero overstates P&L and can lead to incorrect risk calculations and premature strategy triggers.",
            "alternative": "Set futures_fee_per_contract to match your LS account plan (default $7.5/contract one-way).",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Realtime futures account monitor",
            "description": "Subscribe to live overseas futures account updates and display positions every 10 seconds.",
            "workflow_snippet": {
                "id": "futures-real-account-display",
                "name": "Realtime Futures Account Monitor",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "real_account", "type": "OverseasFuturesRealAccountNode", "stay_connected": True, "futures_fee_per_contract": 7.5},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 10, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Live Futures Positions", "data": "{{ nodes.throttle.data }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real_account"},
                    {"from": "real_account", "to": "throttle"},
                    {"from": "throttle", "to": "display"},
                ],
                "credentials": [
                    {
                        "credential_id": "futures_cred",
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "Throttled every 10s: positions list with live net P&L, balance with margin details and orderable margin.",
        },
        {
            "title": "Realtime margin guard with auto-liquidation",
            "description": 'Monitor futures margin in realtime and liquidate position when margin falls below safety threshold. Component demonstration only: add validated signal, account/pending, sizing, session and persistent duplicate-submission guards before live trading.',
            "workflow_snippet": {
                "id": "futures-margin-guard",
                "name": "Futures Margin Guard",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "real_account", "type": "OverseasFuturesRealAccountNode", "stay_connected": True},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 5, "pass_first": True},
                    {"id": "condition", "type": "ConditionNode", "plugin": "StopLoss", "positions": "{{ nodes.real_account.positions }}", "fields": {"threshold_pct": -3.0}},
                    {'id': 'order', 'type': 'OverseasFuturesNewOrderNode', 'side': 'sell', 'order_type': 'market', 'order': {'symbol': '{{ item.symbol }}', 'exchange': '{{ item.exchange }}', 'quantity': '{{ item.quantity }}'}},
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
                        "credential_id": "futures_cred",
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "When StopLoss signals a stop: NewOrderNode fires a market sell to liquidate the position.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Broker connection is auto-injected from the upstream OverseasFuturesBrokerNode. Set futures_fee_per_contract to match your actual account plan.",
        "output_consumption": "Four ports: held_symbols (array), balance (object with margin fields), open_orders (array), positions (array). All array ports auto-iterate; insert ThrottleNode before strategy logic.",
        "common_combinations": [
            "OverseasFuturesRealAccountNode → ThrottleNode → ConditionNode (realtime strategy gate)",
            "OverseasFuturesRealAccountNode.positions → PortfolioNode (risk aggregation)",
            "OverseasFuturesRealAccountNode.held_symbols → SplitNode → OverseasFuturesRealMarketDataNode",
        ],
        "pitfalls": [
            "Without ThrottleNode every WebSocket tick triggers the full downstream DAG — always throttle before expensive operations",
            "futures_fee_per_contract must reflect your real account rate; an incorrect value distorts P&L and risk signals",
        ],
    }

    stay_connected: bool = Field(
        default=True,
        description="Keep WebSocket connection alive between flow executions.",
    )
    sync_interval_sec: int = Field(
        default=30, description="REST API sync interval (seconds)"
    )
    futures_fee_per_contract: float = Field(
        default=7.5,
        description="해외선물 계약당 수수료 (USD, 편도). LS증권 기본 $7.5"
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = [
        OutputPort(name="held_symbols", type="symbol_list", description="i18n:ports.held_symbols", fields=SYMBOL_LIST_FIELDS),
        OutputPort(name="balance", type="balance_data", description="i18n:ports.balance", fields=OVERSEAS_FUTURES_REAL_BALANCE_FIELDS),
        OutputPort(name="open_orders", type="order_list", description="i18n:ports.open_orders", fields=ORDER_LIST_FIELDS),
        OutputPort(name="positions", type="position_data", description="i18n:ports.positions", fields=OVERSEAS_FUTURES_REAL_POSITION_FIELDS),
    ]

    _version: ClassVar[str] = "1.0.0"
    _updated_at: ClassVar[str] = "2026-05-19"
    _change_note: ClassVar[Optional[str]] = None

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "futures_fee_per_contract": FieldSchema(
                name="futures_fee_per_contract",
                type=FieldType.NUMBER,
                description="i18n:fields.OverseasFuturesRealAccountNode.futures_fee_per_contract",
                default=7.5,
                min_value=0,
                max_value=100,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example_binding="{{ nodes.config.futures_fee }}",
                example=7.5,
                expected_type="float",
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.OverseasFuturesRealAccountNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
            "sync_interval_sec": FieldSchema(
                name="sync_interval_sec",
                type=FieldType.INTEGER,
                description="i18n:fields.OverseasFuturesRealAccountNode.sync_interval_sec",
                default=30,
                min_value=10,
                max_value=3600,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=30,
                expected_type="int",
            ),
        }


class OverseasFuturesRealOrderEventNode(BaseNode):
    """
    해외선물 실시간 주문 이벤트 노드

    해외선물 주문 체결/거부/취소 이벤트를 실시간으로 수신합니다.
    이벤트 필터: all, TC1(주문접수), TC2(정정/취소), TC3(체결)
    """

    type: Literal["OverseasFuturesRealOrderEventNode"] = "OverseasFuturesRealOrderEventNode"
    category: NodeCategory = NodeCategory.ACCOUNT
    description: str = "i18n:nodes.OverseasFuturesRealOrderEventNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "React immediately to futures fill events (TC3) to update P&L tracking or trigger follow-up orders",
            "Monitor futures order acceptance (TC1) or modification/cancellation confirmations (TC2)",
            "Build event-driven futures strategies that respond to order state changes without polling",
        ],
        "when_not_to_use": [
            "For a snapshot of current open orders — use OverseasFuturesOpenOrdersNode (REST)",
            "For overseas stock order events — use OverseasStockRealOrderEventNode",
            "For Korea domestic stock order events — use KoreaStockRealOrderEventNode",
        ],
        "typical_scenarios": [
            "OverseasFuturesRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode (futures fill log)",
            "OverseasFuturesRealOrderEventNode.rejected → TelegramNode (rejection alert)",
            "OverseasFuturesRealOrderEventNode.filled → ConditionNode (verify fill then place hedge leg)",
        ],
    }
    _features: ClassVar[List[str]] = [
        "Emits five event ports: accepted, filled, modified, cancelled, rejected — each fires on the corresponding TC event code",
        "event_filter supports TC1 (acceptance), TC2 (modify/cancel), TC3 (fill), or 'all' for all event types",
        "Runs persistently with stay_connected=True; events arrive via WebSocket push without polling",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Placing a new order directly on the `filled` port without symbol validation",
            "reason": "All futures fills for any contract fire on the `filled` port; unconditional new orders create an unintended chain for every fill.",
            "alternative": "Add a ConditionNode or IfNode that checks `item.symbol == target_contract` before placing any follow-up order.",
        },
        {
            "pattern": "Using OverseasFuturesRealOrderEventNode with an OverseasStockBrokerNode upstream",
            "reason": "Product scope mismatch: the stock broker WebSocket stream does not carry futures TC events.",
            "alternative": "Always wire OverseasFuturesBrokerNode → OverseasFuturesRealOrderEventNode via a main edge.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Futures fill event display",
            "description": "Subscribe to futures fill events and log each confirmed trade.",
            "workflow_snippet": {
                "id": "futures-real-order-event-display",
                "name": "Futures Fill Event Display",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "order_event", "type": "OverseasFuturesRealOrderEventNode", "event_filter": "TC3", "stay_connected": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Futures Fill Events", "data": "{{ nodes.order_event.filled }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "display"},
                ],
                "credentials": [
                    {
                        "credential_id": "futures_cred",
                        "type": "broker_ls_overseas_futures",
                        "data": [
                            {"key": "appkey", "value": "", "type": "password", "label": "App Key"},
                            {"key": "appsecret", "value": "", "type": "password", "label": "App Secret"},
                        ],
                    }
                ],
            },
            "expected_output": "On each TC3 fill: filled port emits {order_id, symbol, exchange, side, quantity, price, fill_time}; TableDisplayNode logs the event.",
        },
        {
            "title": "Futures rejection alert via Telegram",
            "description": "Send a Telegram alert whenever an overseas futures order is rejected.",
            "workflow_snippet": {
                "id": "futures-order-rejection-alert",
                "name": "Futures Order Rejection Alert",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "order_event", "type": "OverseasFuturesRealOrderEventNode", "event_filter": "all", "stay_connected": True},
                    {"id": "telegram", "type": "TelegramNode", "credential_id": "tg_cred", "message": "Futures order rejected: {{ nodes.order_event.rejected.symbol }} {{ nodes.order_event.rejected.order_id }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "order_event"},
                    {"from": "order_event", "to": "telegram"},
                ],
                "credentials": [
                    {
                        "credential_id": "futures_cred",
                        "type": "broker_ls_overseas_futures",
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
            "expected_output": "On each rejected event: TelegramNode sends the rejection message with symbol and order_id.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "No input ports. Broker connection is auto-injected from the upstream OverseasFuturesBrokerNode. Set event_filter to a specific TC code or 'all'.",
        "output_consumption": "Five ports (accepted, filled, modified, cancelled, rejected) each fire independently on the corresponding broker event. Wire each port to its own downstream chain.",
        "common_combinations": [
            "OverseasFuturesRealOrderEventNode.filled → FieldMappingNode → TableDisplayNode",
            "OverseasFuturesRealOrderEventNode.rejected → TelegramNode (alert)",
            "OverseasFuturesRealOrderEventNode.filled → ConditionNode (hedge trigger)",
        ],
        "pitfalls": [
            "All five ports are independent; wiring multiple ports to the same heavy downstream chain may cause concurrent executions per event",
            "event_filter='all' receives all TC codes; scope to TC3 when only fill confirmation is needed to reduce noise",
        ],
    }

    event_filter: str = Field(
        default="all",
        description="i18n:fields.OverseasFuturesRealOrderEventNode.event_filter"
    )
    stay_connected: bool = Field(
        default=True,
        description="i18n:fields.OverseasFuturesRealOrderEventNode.stay_connected"
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = [
        OutputPort(name="status", type="string", description="Subscription status; subscribed only after successful registration."),
        OutputPort(name="error", type="string", description="Subscription failure when unavailable."),
        OutputPort(name="accepted", type="order_event", description="i18n:ports.accepted", fields=ORDER_EVENT_FIELDS),
        OutputPort(name="filled", type="order_event", description="i18n:ports.filled", fields=ORDER_EVENT_FIELDS + [
            {"name": "tr_cd", "type": "string", "description": "Native stream identifier (TC3 for executions)."},
            {"name": "svc_id", "type": "string", "description": "Native service classifier; require CH01 for a positive execution."},
            {"name": "order_date", "type": "string", "description": "Observed broker order date, YYYYMMDD; no local date fallback."},
            {"name": "fill_no", "type": "string", "description": "Observed TC3 execution identity; never equate with REST execution numbers."},
            {"name": "fill_time", "type": "string", "description": "Observed TC3 execution time."},
        ]),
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
                description="i18n:fields.OverseasFuturesRealOrderEventNode.event_filter",
                default="all",
                enum_values=["all", "TC1", "TC2", "TC3"],
                enum_labels={
                    "all": "i18n:enums.event_filter_futures.all",
                    "TC1": "i18n:enums.event_filter_futures.TC1",
                    "TC2": "i18n:enums.event_filter_futures.TC2",
                    "TC3": "i18n:enums.event_filter_futures.TC3"
                },
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "stay_connected": FieldSchema(
                name="stay_connected",
                type=FieldType.BOOLEAN,
                description="i18n:fields.OverseasFuturesRealOrderEventNode.stay_connected",
                default=True,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                ui_component=UIComponent.CHECKBOX,
            ),
        }
