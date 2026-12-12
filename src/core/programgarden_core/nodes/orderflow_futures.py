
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
    OVERSEAS_FUTURES_TRADE_FIELDS,
    OVERSEAS_FUTURES_ORDERBOOK_FIELDS,
    OVERSEAS_FUTURES_CVD_FIELDS,
    OVERSEAS_FUTURES_IMBALANCE_FIELDS,
    OVERSEAS_FUTURES_FOOTPRINT_FIELDS,
    OVERSEAS_FUTURES_VOLUME_PROFILE_FIELDS,
    OVERSEAS_FUTURES_DELTA_BAR_FIELDS,
    OVERSEAS_FUTURES_TAPE_WINDOW_FIELDS,
)


class OverseasFuturesOrderFlowNode(BaseNode):
    """
    해외선물 체결 강도(주문흐름) 집계 노드

    상류 OverseasFuturesRealMarketDataNode 의 건별 체결(trades)과 선택적
    5단계 호가(orderbook)를 받아 CVD·큰 체결·호가 쏠림·풋프린트·볼륨프로파일을
    '보기 시작한 때부터' 누적해 낸다. 실시간 source 가 아니라 계산 transform 이라
    매 체결 틱에 하류로서 재실행되며 node_state 에 누적한다.
    """

    type: Literal["OverseasFuturesOrderFlowNode"] = "OverseasFuturesOrderFlowNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasFuturesOrderFlowNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Turn the per-trade `trades` stream of OverseasFuturesRealMarketDataNode into order-flow signals: cumulative volume delta (CVD), large trades, footprint, and volume profile (POC/LVN/HVN)",
            "Detect aggressive buying/selling (CVD direction, large trades) to confirm a pullback entry near a low-volume node (Auction Market Theory / LVN playbook)",
            "Measure orderbook imbalance (5-level bid/ask remaining-quantity tilt) when `include_orderbook=True` on the upstream market-data node",
        ],
        "when_not_to_use": [
            
            "For overseas-stock or Korean-stock order flow — this node is futures-only (LS OVC/OVH)",
            "To reconstruct historical CVD/footprint — impossible: past tick feeds carry no trade side, so this node only accumulates from when it starts observing",
            "For bar-based signals (MA cross, RSI) — use OverseasFuturesHistoricalDataNode → ConditionNode instead",
        ],
        "typical_scenarios": [
            "OverseasFuturesRealMarketDataNode(include_orderbook=True) → OverseasFuturesOrderFlowNode → ThrottleNode → ConditionNode → OverseasFuturesNewOrderNode",
            "OverseasFuturesOrderFlowNode.volume_profile → ConditionNode (price near LVN) + .cvd (direction) + .large_trades (aggression) → TelegramNode",
            "OverseasFuturesOrderFlowNode.cvd → TableDisplayNode (live CVD monitor)",
        ],
    }
    _features: ClassVar[List[str]] = [
        
        "COMPUTATION transform (not a realtime source): re-runs on each upstream trade tick and accumulates in node_state",
        "cvd: cumulative volume delta = Σ(buy quantity) − Σ(sell quantity) since observation began, with buy_volume/sell_volume and the observation start time `since`",
        "large_trades: the most recent trades whose per-trade quantity is at/above the threshold. Default threshold is the 99th percentile of observed trade sizes (adaptive, no per-symbol hardcoding); until 200 trades are seen it reports warming_up and no large trades. Set large_trade_qty for a fixed absolute threshold. Every result carries threshold_used/threshold_basis.",
        "imbalance: 5-level orderbook bid/ask total remaining-quantity ratio and tilt (bid/ask/balanced); needs the upstream node's opt-in `orderbook` port. basis='ls_orderbook_5level'.",
        "footprint: per-price-bucket buy/sell volume and delta; buckets are round(price/tick_size). Needs tick_size — without it the footprint port returns error='tick_size_required' (never a silent empty).",
        "volume_profile: POC (raw max-volume price) and the 70% value area, plus LVN/HVN classified on a centred 3-bucket moving average (so single-tick wiggles don't each become a node) and filtered by volume ratio to the POC — LVN <= lvn_ratio (default 0.30), HVN >= hvn_ratio (default 0.70), POC excluded from HVN. Returns at most max_nodes (default 5) each with {price, volume, ratio_to_poc}, LVN by lowest ratio and HVN by highest. Fewer than 5 buckets -> empty with reason, never fabricated. Needs tick_size; otherwise error='tick_size_required'.",
        "side is the LS trade-side classifier (OVC cgubun: '+'→buy, '-'→sell), NOT a confirmed buy/sell initiator — side_basis='ls_trade_classifier' accompanies every side-bearing output.",
        "Does NOT use OVC msvolume/mdvolume (LS leaves them empty); all volumes come from per-trade trdq×side. State is in-memory and resets on process restart; session resets when the exchange trading day (OVC ovsmkend) changes — at the daily reopen after the CME maintenance break, not at Chicago midnight.",
        "delta_bars (optional, set bar_minutes): a per-bar time series [{bar_start, buy, sell, delta, cvd_close, trade_count}] bucketed by observation time (UTC), for CVD / delta-divergence over N-minute bars. Empty when bar_minutes is unset.",
        "window_minutes (optional): compute cvd / large_trades / footprint / volume_profile over the trailing N minutes instead of the whole session; the output carries a `scope` describing the rolling interval. Omit for session accumulation (unchanged default).",
        "Interval volume profile (optional): profile_from/profile_to (observed_at UTC ISO) or profile_last_minutes restrict the volume_profile to one leg (e.g. an impulse leg per the LVN playbook); volume_profile echoes the `scope` actually used.",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Wiring OverseasFuturesOrderFlowNode directly to an order or AI node without a ThrottleNode",
            "reason": "The upstream market-data node re-triggers this transform on every trade tick; an unthrottled order/AI node downstream would fire at tick frequency.",
            "alternative": "Insert ThrottleNode (mode=latest) between OverseasFuturesOrderFlowNode and any order/condition/AI node.",
        },
        {
            "pattern": "Reading footprint/volume_profile without setting tick_size",
            "reason": "Price bucketing needs the contract tick size; LS OVC/OVH do not carry it. Without tick_size those ports return error='tick_size_required'.",
            "alternative": "Set tick_size (e.g. 0.25 for MNQ/NQ E-mini) or bind it from OverseasFuturesContractInfoNode.value.tick_size.",
        },
        {
            "pattern": "Expecting cumulative buy/sell volume from LS (msvolume/mdvolume)",
            "reason": "LS leaves those fields empty for overseas futures, so this node never reads them; CVD is built from per-trade quantity and side.",
            "alternative": "Use the cvd / buy_volume / sell_volume outputs, which accumulate from per-trade trdq×side since observation began.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "CVD + large-trade confirmation near an LVN (alert)",
            "description": "Stream MNQZ26 trades and orderbook, aggregate order flow, and alert when price revisits a low-volume node with aggressive buying.",
            "workflow_snippet": {
                "id": "overseas_futures_orderflow_lvn_alert",
                "name": "Futures Order-Flow LVN Alert",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "split", "type": "SplitNode", "array": [{"symbol": "MNQZ26", "exchange": "CME"}]},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": "{{ nodes.split.item }}", "stay_connected": True, "include_orderbook": True},
                    {"id": "flow", "type": "OverseasFuturesOrderFlowNode", "trades": "{{ nodes.real.trades }}", "orderbook": "{{ nodes.real.orderbook }}", "tick_size": 0.25, "large_trade_qty": 25},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 10, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Live CVD", "data": "{{ nodes.flow.cvd }}"},
                    {"id": "split_results", "type": "AggregateNode", "mode": "collect"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "split"},
                    {"from": "split", "to": "real"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "flow"},
                    {"from": "flow", "to": "throttle"},
                    {"from": "throttle", "to": "display"},
                    {"from": "display", "to": "split_results"},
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
            "expected_output": "cvd updates on each throttled tick: {symbol, cvd, buy_volume, sell_volume, since, side_basis, session_date}; volume_profile exposes poc/lvn/hvn for the LVN-revisit condition.",
        },
        {
            "title": "Session volume profile and footprint without the orderbook",
            "description": "Watch one futures contract's trades only (no orderbook subscription) and show the session POC, value area and low-volume nodes built from real traded volume since the stream started.",
            "workflow_snippet": {
                "id": "overseas_futures_orderflow_profile",
                "name": "Futures Session Volume Profile",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": {"symbol": "MNQZ26", "exchange": "CME"}, "stay_connected": True},
                    {"id": "flow", "type": "OverseasFuturesOrderFlowNode", "trades": "{{ nodes.real.trades }}", "tick_size": 0.25},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 30, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Session profile", "data": "{{ nodes.flow.volume_profile }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "flow"},
                    {"from": "flow", "to": "throttle"},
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
            "expected_output": "volume_profile: {symbol, poc, poc_volume, value_area, lvn:[{price, volume, ratio_to_poc}], hvn:[...], tick_size_used, since}; imbalance is null because include_orderbook is off (no orderbook to read).",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "Bind `trades` to `{{ nodes.<real>.trades }}` of an upstream "
            "OverseasFuturesRealMarketDataNode (required). For imbalance, set that node's "
            "include_orderbook=True and bind `orderbook` to `{{ nodes.<real>.orderbook }}`. "
            "Set tick_size (the contract's minimum price increment) for footprint/volume_profile, "
            "or bind it from OverseasFuturesContractInfoNode.value.tick_size."
        ),
        "output_consumption": (
            "Six ports: `cvd` (object), `large_trades` (array of trades), `imbalance` (object; only when orderbook is provided), "
            "`footprint` (object with price buckets), `volume_profile` (object with poc/lvn/hvn/value_area), "
            "`delta_bars` (array of per-bar deltas; empty unless bar_minutes is set). "
            "Every side-bearing output carries side_basis='ls_trade_classifier' (LS classifier, not a confirmed initiator) and a `since` "
            "observation-start time. footprint/volume_profile carry error='tick_size_required' when tick_size is missing. "
            "When window_minutes or profile_from/to/last_minutes are set, the affected outputs carry a `scope` object naming the actual interval. "
            "ALWAYS insert ThrottleNode before any order/AI node downstream."
        ),
        "common_combinations": [
            "OverseasFuturesRealMarketDataNode → OverseasFuturesOrderFlowNode → ThrottleNode → ConditionNode → OverseasFuturesNewOrderNode",
            "OverseasFuturesOrderFlowNode.volume_profile → ConditionNode (price near LVN/POC)",
            "OverseasFuturesOrderFlowNode.cvd → TableDisplayNode (live CVD)",
        ],
        "pitfalls": [
            "CVD/footprint/volume_profile accumulate only from when observation starts and reset on process restart — surface the `since` time; they are not historical.",
            "side is the LS trade-side classifier, not a guaranteed buy/sell initiator — never present it as confirmed aggression.",
            "footprint/volume_profile need tick_size; without it they return error='tick_size_required' instead of silently empty buckets.",
        ],
    }

    trades: Any = Field(
        default=None,
        description="Per-trade stream bound from OverseasFuturesRealMarketDataNode.trades",
    )
    orderbook: Any = Field(
        default=None,
        description="Optional 5-level orderbook snapshot bound from OverseasFuturesRealMarketDataNode.orderbook (include_orderbook=True)",
    )

    tick_size: Optional[float] = Field(
        default=None,
        description="Contract minimum price increment for price bucketing (footprint/volume_profile). Omit to disable those ports.",
    )
    large_trade_qty: Optional[int] = Field(
        default=None,
        description="Absolute large-trade threshold (per-trade quantity >= this). Omit to use the adaptive 99th-percentile default.",
    )
    large_trade_window: int = Field(
        default=100,
        description="Number of most-recent large trades to keep.",
    )
    bucket_mode: Literal["tick_multiple", "price_step"] = Field(
        default="tick_multiple",
        description="Footprint bucketing: tick_multiple = round(price/tick_size); price_step = same (reserved).",
    )
    session_reset: Literal["exchange_day", "none"] = Field(
        default="exchange_day",
        description="exchange_day resets accumulation when the exchange trading day (OVC ovsmkend) changes, i.e. at the daily reopen; none never resets.",
    )
    lvn_ratio: float = Field(
        default=0.30,
        description="A price counts as a Low Volume Node only if its smoothed volume is at or below this fraction of the POC's volume (0.30 = 30%).",
    )
    hvn_ratio: float = Field(
        default=0.70,
        description="A price counts as a High Volume Node only if its smoothed volume is at or above this fraction of the POC's volume (0.70 = 70%).",
    )
    max_nodes: int = Field(
        default=5,
        description="Maximum LVN and HVN each to return, ordered by significance (LVN lowest ratio first, HVN highest).",
    )
    bar_minutes: Optional[int] = Field(
        default=None,
        description="Emit a per-bar delta time series (delta_bars) bucketed to this many minutes (e.g. 1, 5) for CVD / delta-divergence. Omit to leave delta_bars empty.",
    )
    window_minutes: Optional[int] = Field(
        default=None,
        description="Compute cvd / large_trades / footprint / volume_profile over the trailing N minutes (rolling) instead of the whole session. Omit for session accumulation (default).",
    )
    profile_from: Optional[str] = Field(
        default=None,
        description="Volume-profile interval start as an observed_at timestamp (UTC ISO, matched against each trade's observed_at). Use with profile_to to profile only one leg (e.g. an impulse leg).",
    )
    profile_to: Optional[str] = Field(
        default=None,
        description="Volume-profile interval end (UTC ISO). Pair with profile_from.",
    )
    profile_last_minutes: Optional[int] = Field(
        default=None,
        description="Compute the volume profile over only the last N minutes (alternative to profile_from/profile_to). profile_from/to take precedence if both are set.",
    )

    _inputs: List[InputPort] = [
        InputPort(name="trades", type="trade_list", description="i18n:ports.futures_trades"),
        InputPort(name="orderbook", type="orderbook", required=False, description="i18n:ports.futures_orderbook"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="cvd", type="object", description="i18n:ports.orderflow_cvd", fields=OVERSEAS_FUTURES_CVD_FIELDS),
        OutputPort(name="large_trades", type="trade_list", description="i18n:ports.orderflow_large_trades", fields=OVERSEAS_FUTURES_TRADE_FIELDS),
        OutputPort(name="imbalance", type="object", description="i18n:ports.orderflow_imbalance", fields=OVERSEAS_FUTURES_IMBALANCE_FIELDS),
        OutputPort(name="footprint", type="object", description="i18n:ports.orderflow_footprint", fields=OVERSEAS_FUTURES_FOOTPRINT_FIELDS),
        OutputPort(name="volume_profile", type="object", description="i18n:ports.orderflow_volume_profile", fields=OVERSEAS_FUTURES_VOLUME_PROFILE_FIELDS),
        OutputPort(name="delta_bars", type="array", description="i18n:ports.orderflow_delta_bars", fields=OVERSEAS_FUTURES_DELTA_BAR_FIELDS),
    ]

    _version: ClassVar[str] = "1.2.0"
    _updated_at: ClassVar[str] = "2026-10-28"
    _change_note: ClassVar[Optional[str]] = (
        "Add per-bar delta_bars, rolling window_minutes, and an interval volume profile (profile_from/to/last_minutes)."
    )

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "trades": FieldSchema(
                name="trades",
                type=FieldType.ARRAY,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.trades",
                description="i18n:fields.OverseasFuturesOrderFlowNode.trades",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example_binding="{{ nodes.real.trades }}",
                bindable_sources=["OverseasFuturesRealMarketDataNode.trades"],
                expected_type="array<trade>",
                help_text="i18n:fields.OverseasFuturesOrderFlowNode.trades.help_text",
            ),
            "orderbook": FieldSchema(
                name="orderbook",
                type=FieldType.OBJECT,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.orderbook",
                description="i18n:fields.OverseasFuturesOrderFlowNode.orderbook",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example_binding="{{ nodes.real.orderbook }}",
                bindable_sources=["OverseasFuturesRealMarketDataNode.orderbook"],
                expected_type="object<orderbook>",
                help_text="i18n:fields.OverseasFuturesOrderFlowNode.orderbook.help_text",
            ),
            "tick_size": FieldSchema(
                name="tick_size",
                type=FieldType.NUMBER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.tick_size",
                description="i18n:fields.OverseasFuturesOrderFlowNode.tick_size",
                default=None,
                min_value=0,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=0.25,
                example_binding="{{ nodes.contract.value.tick_size }}",
                expected_type="float",
            ),
            "large_trade_qty": FieldSchema(
                name="large_trade_qty",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.large_trade_qty",
                description="i18n:fields.OverseasFuturesOrderFlowNode.large_trade_qty",
                default=None,
                min_value=1,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=25,
                expected_type="int",
            ),
            "large_trade_window": FieldSchema(
                name="large_trade_window",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.large_trade_window",
                description="i18n:fields.OverseasFuturesOrderFlowNode.large_trade_window",
                default=100,
                min_value=1,
                max_value=1000,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=100,
                expected_type="int",
            ),
            "bucket_mode": FieldSchema(
                name="bucket_mode",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.bucket_mode",
                description="i18n:fields.OverseasFuturesOrderFlowNode.bucket_mode",
                default="tick_multiple",
                enum_values=["tick_multiple", "price_step"],
                enum_labels={
                    "tick_multiple": "i18n:enums.orderflow_bucket_mode.tick_multiple",
                    "price_step": "i18n:enums.orderflow_bucket_mode.price_step",
                },
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "session_reset": FieldSchema(
                name="session_reset",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.session_reset",
                description="i18n:fields.OverseasFuturesOrderFlowNode.session_reset",
                default="exchange_day",
                enum_values=["exchange_day", "none"],
                enum_labels={
                    "exchange_day": "i18n:enums.orderflow_session_reset.exchange_day",
                    "none": "i18n:enums.orderflow_session_reset.none",
                },
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "lvn_ratio": FieldSchema(
                name="lvn_ratio",
                type=FieldType.NUMBER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.lvn_ratio",
                description="i18n:fields.OverseasFuturesOrderFlowNode.lvn_ratio",
                default=0.30,
                min_value=0,
                max_value=1,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=0.30,
                expected_type="float",
            ),
            "hvn_ratio": FieldSchema(
                name="hvn_ratio",
                type=FieldType.NUMBER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.hvn_ratio",
                description="i18n:fields.OverseasFuturesOrderFlowNode.hvn_ratio",
                default=0.70,
                min_value=0,
                max_value=1,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=0.70,
                expected_type="float",
            ),
            "max_nodes": FieldSchema(
                name="max_nodes",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.max_nodes",
                description="i18n:fields.OverseasFuturesOrderFlowNode.max_nodes",
                default=5,
                min_value=1,
                max_value=50,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=5,
                expected_type="int",
            ),
            "bar_minutes": FieldSchema(
                name="bar_minutes",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.bar_minutes",
                description="i18n:fields.OverseasFuturesOrderFlowNode.bar_minutes",
                default=None,
                min_value=1,
                max_value=1440,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.BOTH,
                example=1,
                expected_type="int",
            ),
            "window_minutes": FieldSchema(
                name="window_minutes",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.window_minutes",
                description="i18n:fields.OverseasFuturesOrderFlowNode.window_minutes",
                default=None,
                min_value=1,
                max_value=1440,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.BOTH,
                example=15,
                expected_type="int",
            ),
            "profile_from": FieldSchema(
                name="profile_from",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.profile_from",
                description="i18n:fields.OverseasFuturesOrderFlowNode.profile_from",
                default=None,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.BOTH,
                expected_type="string",
            ),
            "profile_to": FieldSchema(
                name="profile_to",
                type=FieldType.STRING,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.profile_to",
                description="i18n:fields.OverseasFuturesOrderFlowNode.profile_to",
                default=None,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.BOTH,
                expected_type="string",
            ),
            "profile_last_minutes": FieldSchema(
                name="profile_last_minutes",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesOrderFlowNode.profile_last_minutes",
                description="i18n:fields.OverseasFuturesOrderFlowNode.profile_last_minutes",
                default=None,
                min_value=1,
                max_value=1440,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.BOTH,
                example=30,
                expected_type="int",
            ),
        }


class OverseasFuturesTradeTapeNode(BaseNode):
    """
    해외선물 체결 기록(trade tape) 노드

    상류 OverseasFuturesRealMarketDataNode 의 건별 체결(trades)과 선택적 5단계
    호가(orderbook)를 창(window) 단위로 쌓아, 창 안의 '날 체결 목록'을 그대로 낸다.
    사용자가 CodeNode 로 직접 체결 강도 지표(흡수·빙산·휩쓸기·봉별 델타 다이버전스
    등)를 계산할 때 쓰는 저수준 버퍼다. 실시간 source 가 아니라 계산 transform 이라
    매 체결 틱에 하류로서 재실행되며 node_state 에 누적한다.

    엔진이 책임지는 것: 쌓기 · 중복 제거(seq) · 세션 리셋(ovsmkend) · 보기 시작(since)
    · side_basis · 창 밖은 오래된 것부터 제거 · 메모리 상한(max_items) 초과 시 정직한
    truncated/dropped 표시. CodeNode 는 실행 사이 상태가 없어 날 체결을 직접 못 모으므로
    이 노드가 그 상태를 대신 들고 있는다.
    """

    type: Literal["OverseasFuturesTradeTapeNode"] = "OverseasFuturesTradeTapeNode"
    category: NodeCategory = NodeCategory.MARKET
    description: str = "i18n:nodes.OverseasFuturesTradeTapeNode.description"
    _img_url: ClassVar[str] = ""
    _product_scope: ClassVar[ProductScope] = ProductScope.FUTURES
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.LS

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": [
            "Keep a rolling window of raw per-trade records (price, quantity, LS-classifier side, time, seq) from OverseasFuturesRealMarketDataNode.trades so a CodeNode can compute a custom order-flow metric that needs the trade-by-trade tape",
            "Build bespoke intensity signals the prebuilt OverseasFuturesOrderFlowNode does not cover — e.g. large-sell absorption over the last 5 minutes, iceberg/sweep detection, per-bar delta divergence — by iterating the trades the engine accumulates for you",
            "Keep the last N trades or the current session's trades (not just one tick) available to a CodeNode, which otherwise has no memory across executions",
        ],
        "when_not_to_use": [
            
            "For common prebuilt metrics (CVD, large trades, footprint, POC/LVN/HVN, orderbook imbalance) — use OverseasFuturesOrderFlowNode instead of recomputing them in code",
            "For overseas-stock or Korean-stock trades — this node is futures-only (LS OVC/OVH)",
            "To reconstruct historical trades — the tape only holds what it observed live since it started (past tick feeds carry no trade side); it is not a backfill",
        ],
        "typical_scenarios": [
            "OverseasFuturesRealMarketDataNode → OverseasFuturesTradeTapeNode(window_mode=minutes, window_minutes=5) → CodeNode (custom absorption metric) → ThrottleNode → ConditionNode",
            "OverseasFuturesTradeTapeNode(window_mode=trades, window_trades=2000) → CodeNode (per-minute delta from the raw tape) → TableDisplayNode",
            "OverseasFuturesRealMarketDataNode(include_orderbook=True) → OverseasFuturesTradeTapeNode(include_orderbook_snapshots=True) → CodeNode (trade-at-bid/ask classification)",
        ],
    }
    _features: ClassVar[List[str]] = [
        
        "COMPUTATION transform (not a realtime source): re-runs on each upstream trade tick and accumulates the window in node_state",
        "trades: the window's raw per-trade records (price, quantity, side, side_basis='ls_trade_classifier', trade_time (exchange-local), observed_at, seq) in time order — the low-level tape a CodeNode iterates to build any custom metric",
        "window_mode controls what the window holds: minutes (trailing window_minutes by observation time), trades (the last window_trades), or session (the whole exchange-day). Dedupe is by seq; out-of-window trades are evicted oldest-first.",
        "max_items is a hard cap for memory safety: if the logical window exceeds it, the oldest trades are dropped and window.truncated=true with a running window.dropped count (never a silent loss).",
        "include_orderbook_snapshots (default off): when on and the upstream node exposes orderbook, keeps the most recent orderbook_snapshots_max 5-level snapshots alongside the tape; off by default so nothing extra is retained.",
        "side is the LS trade-side classifier (OVC cgubun), NOT a confirmed buy/sell initiator; the window carries `since` (observation start) and session_date, and session resets when the exchange trading day (OVC ovsmkend) changes — at the daily reopen after the CME maintenance break, not at Chicago midnight. State is in-memory and resets on process restart.",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = [
        {
            "pattern": "Using the trade tape to recompute CVD / footprint / POC that OverseasFuturesOrderFlowNode already provides",
            "reason": "Those are prebuilt, tested, and cheaper; the tape is for metrics the prebuilt node does not cover.",
            "alternative": "Use OverseasFuturesOrderFlowNode for the common signals; reserve the tape + CodeNode for bespoke logic.",
        },
        {
            "pattern": "Wiring the tape straight into an order or AI node without a ThrottleNode",
            "reason": "The upstream market-data node re-triggers this transform on every trade tick, so a downstream order/AI node would fire at tick frequency.",
            "alternative": "Put the CodeNode and a ThrottleNode (mode=latest) between the tape and any order/condition/AI node.",
        },
        {
            "pattern": "Setting window_mode=session with a tiny max_items on a very active contract",
            "reason": "A full session can hold far more trades than a small cap, so the window silently represents only the tail — window.truncated flags this but the metric may be wrong.",
            "alternative": "Use window_mode=minutes/trades for a bounded window, or raise max_items knowingly for session mode.",
        },
    ]
    _examples: ClassVar[List[Dict[str, Any]]] = [
        {
            "title": "Custom large-sell absorption over the last 5 minutes (code node)",
            "description": "Keep a 5-minute tape of MNQZ26 trades and let a CodeNode measure how much aggressive selling was absorbed without price falling — a bespoke metric the prebuilt order-flow node does not provide.",
            "workflow_snippet": {
                "id": "overseas_futures_tape_absorption",
                "name": "Futures Tape Absorption (5m)",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": {"symbol": "MNQZ26", "exchange": "CME"}, "stay_connected": True},
                    {"id": "tape", "type": "OverseasFuturesTradeTapeNode", "trades": "{{ nodes.real.trades }}", "window_mode": "minutes", "window_minutes": 5},
                    {"id": "absorb", "type": "CodeNode",
                     "code": "async def execute(data, params, context):\n    trades = params.get('tape') or []\n    sell = sum(t.get('quantity', 0) for t in trades if t.get('side') == 'sell')\n    prices = [t.get('price') for t in trades if t.get('price')]\n    drop = (prices[0] - min(prices)) if prices else 0\n    return {'sell_volume_5m': sell, 'price_drop_5m': drop, 'absorbed': sell > 0 and drop <= 0}",
                     "params": {"tape": "{{ nodes.tape.trades }}"}},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 10, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Absorption", "data": "{{ nodes.absorb.result }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "tape"},
                    {"from": "tape", "to": "absorb"},
                    {"from": "absorb", "to": "throttle"},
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
            "expected_output": "tape.trades is the last 5 minutes of raw trades; tape.window reports {mode:'minutes', window_minutes:5, since, first_at, last_at, count, truncated, dropped, session_date}; the CodeNode returns the custom absorption numbers.",
        },
        {
            "title": "Per-minute delta from the raw tape (code node)",
            "description": "Hold the last 2000 trades and let a CodeNode group them into one-minute buckets of buy minus sell volume — a custom per-bar delta built directly from the tape.",
            "workflow_snippet": {
                "id": "overseas_futures_tape_minute_delta",
                "name": "Futures Tape Per-Minute Delta",
                "nodes": [
                    {"id": "start", "type": "StartNode"},
                    {"id": "broker", "type": "OverseasFuturesBrokerNode", "credential_id": "futures_cred", "paper_trading": True},
                    {"id": "real", "type": "OverseasFuturesRealMarketDataNode", "symbol": {"symbol": "MNQZ26", "exchange": "CME"}, "stay_connected": True},
                    {"id": "tape", "type": "OverseasFuturesTradeTapeNode", "trades": "{{ nodes.real.trades }}", "window_mode": "trades", "window_trades": 2000},
                    {"id": "delta", "type": "CodeNode",
                     "code": "async def execute(data, params, context):\n    trades = params.get('tape') or []\n    bars = {}\n    for t in trades:\n        key = (t.get('trade_time') or '')[:4]\n        b = bars.setdefault(key, {'buy': 0, 'sell': 0})\n        b[t.get('side')] = b.get(t.get('side'), 0) + t.get('quantity', 0)\n    out = [{'minute': k, 'delta': v['buy'] - v['sell']} for k, v in sorted(bars.items())]\n    return {'minute_delta': out}",
                     "params": {"tape": "{{ nodes.tape.trades }}"}},
                    {"id": "throttle", "type": "ThrottleNode", "mode": "latest", "interval_sec": 30, "pass_first": True},
                    {"id": "display", "type": "TableDisplayNode", "title": "Minute delta", "data": "{{ nodes.delta.result }}"},
                ],
                "edges": [
                    {"from": "start", "to": "broker"},
                    {"from": "broker", "to": "real"},
                    {"from": "real", "to": "tape"},
                    {"from": "tape", "to": "delta"},
                    {"from": "delta", "to": "throttle"},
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
            "expected_output": "tape.trades holds up to 2000 recent raw trades; the CodeNode returns minute_delta = per-minute buy−sell volume computed from the tape.",
        },
    ]
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": (
            "Bind `trades` to `{{ nodes.<real>.trades }}` of an upstream OverseasFuturesRealMarketDataNode (required). "
            "To also keep orderbook snapshots, set that node's include_orderbook=True, set this node's "
            "include_orderbook_snapshots=True, and bind `orderbook` to `{{ nodes.<real>.orderbook }}`. "
            "Choose window_mode: minutes (window_minutes), trades (window_trades), or session."
        ),
        "output_consumption": (
            "Three ports: `trades` (the window's raw per-trade records in time order — the tape a CodeNode iterates), "
            "`orderbook_snapshots` (recent 5-level snapshots; empty unless include_orderbook_snapshots is on), and "
            "`window` (an object describing the window: mode, since, first_at, last_at, count, truncated, dropped, session_date). "
            "Feed `trades` into a CodeNode via a params binding (e.g. params.tape = {{ nodes.tape.trades }}) to compute a custom metric. "
            "side is the LS trade-side classifier, not a confirmed initiator. Insert ThrottleNode before any order/AI node downstream."
        ),
        "common_combinations": [
            "OverseasFuturesRealMarketDataNode → OverseasFuturesTradeTapeNode → CodeNode → ThrottleNode → ConditionNode",
            "OverseasFuturesTradeTapeNode.trades → CodeNode (custom intensity metric) → TableDisplayNode",
            "OverseasFuturesTradeTapeNode(include_orderbook_snapshots=True) → CodeNode (trade-vs-quote classification)",
        ],
        "pitfalls": [
            "The tape only holds trades observed since it started and resets on process restart — surface window.since; it is not historical backfill.",
            "window.truncated/window.dropped flag when max_items forced dropping — a very active session can exceed a small cap, so the window may be only the tail.",
            "side is the LS trade-side classifier, not a guaranteed buy/sell initiator — do not present it as confirmed aggression.",
        ],
    }

    trades: Any = Field(
        default=None,
        description="Per-trade stream bound from OverseasFuturesRealMarketDataNode.trades",
    )
    orderbook: Any = Field(
        default=None,
        description="Optional 5-level orderbook snapshot bound from OverseasFuturesRealMarketDataNode.orderbook (include_orderbook=True)",
    )

    window_mode: Literal["minutes", "trades", "session"] = Field(
        default="minutes",
        description="What the window holds: minutes (trailing window_minutes), trades (last window_trades), or session (whole exchange-day).",
    )
    window_minutes: int = Field(
        default=15,
        description="Trailing window length in minutes (window_mode=minutes), by observation time.",
    )
    window_trades: int = Field(
        default=5000,
        description="Number of most-recent trades to keep (window_mode=trades).",
    )
    max_items: int = Field(
        default=50000,
        description="Hard cap on retained trades for memory safety; exceeding it drops oldest and sets window.truncated.",
    )
    include_orderbook_snapshots: bool = Field(
        default=False,
        description="Also keep recent 5-level orderbook snapshots (needs the upstream orderbook port). Default off keeps nothing extra.",
    )
    orderbook_snapshots_max: int = Field(
        default=200,
        description="Number of most-recent orderbook snapshots to keep when include_orderbook_snapshots is on.",
    )
    session_reset: Literal["exchange_day", "none"] = Field(
        default="exchange_day",
        description="exchange_day clears the window when the exchange trading day (OVC ovsmkend) changes, i.e. at the daily reopen; none never clears.",
    )

    _inputs: List[InputPort] = [
        InputPort(name="trades", type="trade_list", description="i18n:ports.futures_trades"),
        InputPort(name="orderbook", type="orderbook", required=False, description="i18n:ports.futures_orderbook"),
    ]
    _outputs: List[OutputPort] = [
        OutputPort(name="trades", type="trade_list", description="i18n:ports.tape_trades", fields=OVERSEAS_FUTURES_TRADE_FIELDS),
        OutputPort(name="orderbook_snapshots", type="array", description="i18n:ports.tape_orderbook_snapshots", fields=OVERSEAS_FUTURES_ORDERBOOK_FIELDS),
        OutputPort(name="window", type="object", description="i18n:ports.tape_window", fields=OVERSEAS_FUTURES_TAPE_WINDOW_FIELDS),
    ]

    _version: ClassVar[str] = "1.0.0"
    _updated_at: ClassVar[str] = "2026-10-28"
    _change_note: ClassVar[Optional[str]] = (
        "New: futures trade tape — raw per-trade window (minutes/trades/session) for custom code-node metrics."
    )

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory, UIComponent, ExpressionMode
        return {
            "trades": FieldSchema(
                name="trades",
                type=FieldType.ARRAY,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.trades",
                description="i18n:fields.OverseasFuturesTradeTapeNode.trades",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example_binding="{{ nodes.real.trades }}",
                bindable_sources=["OverseasFuturesRealMarketDataNode.trades"],
                expected_type="array<trade>",
                help_text="i18n:fields.OverseasFuturesTradeTapeNode.trades.help_text",
            ),
            "orderbook": FieldSchema(
                name="orderbook",
                type=FieldType.OBJECT,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.orderbook",
                description="i18n:fields.OverseasFuturesTradeTapeNode.orderbook",
                default=None,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                example_binding="{{ nodes.real.orderbook }}",
                bindable_sources=["OverseasFuturesRealMarketDataNode.orderbook"],
                expected_type="object<orderbook>",
                help_text="i18n:fields.OverseasFuturesTradeTapeNode.orderbook.help_text",
            ),
            "window_mode": FieldSchema(
                name="window_mode",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.window_mode",
                description="i18n:fields.OverseasFuturesTradeTapeNode.window_mode",
                default="minutes",
                enum_values=["minutes", "trades", "session"],
                enum_labels={
                    "minutes": "i18n:enums.tape_window_mode.minutes",
                    "trades": "i18n:enums.tape_window_mode.trades",
                    "session": "i18n:enums.tape_window_mode.session",
                },
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "window_minutes": FieldSchema(
                name="window_minutes",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.window_minutes",
                description="i18n:fields.OverseasFuturesTradeTapeNode.window_minutes",
                default=15,
                min_value=1,
                max_value=1440,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=15,
                expected_type="int",
            ),
            "window_trades": FieldSchema(
                name="window_trades",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.window_trades",
                description="i18n:fields.OverseasFuturesTradeTapeNode.window_trades",
                default=5000,
                min_value=1,
                max_value=50000,
                category=FieldCategory.PARAMETERS,
                expression_mode=ExpressionMode.BOTH,
                example=5000,
                expected_type="int",
            ),
            "max_items": FieldSchema(
                name="max_items",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.max_items",
                description="i18n:fields.OverseasFuturesTradeTapeNode.max_items",
                default=50000,
                min_value=100,
                max_value=200000,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=50000,
                expected_type="int",
            ),
            "include_orderbook_snapshots": FieldSchema(
                name="include_orderbook_snapshots",
                type=FieldType.BOOLEAN,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.include_orderbook_snapshots",
                description="i18n:fields.OverseasFuturesTradeTapeNode.include_orderbook_snapshots",
                default=False,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
            "orderbook_snapshots_max": FieldSchema(
                name="orderbook_snapshots_max",
                type=FieldType.INTEGER,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.orderbook_snapshots_max",
                description="i18n:fields.OverseasFuturesTradeTapeNode.orderbook_snapshots_max",
                default=200,
                min_value=1,
                max_value=5000,
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
                example=200,
                expected_type="int",
            ),
            "session_reset": FieldSchema(
                name="session_reset",
                type=FieldType.ENUM,
                display_name="i18n:fieldNames.OverseasFuturesTradeTapeNode.session_reset",
                description="i18n:fields.OverseasFuturesTradeTapeNode.session_reset",
                default="exchange_day",
                enum_values=["exchange_day", "none"],
                enum_labels={
                    "exchange_day": "i18n:enums.orderflow_session_reset.exchange_day",
                    "none": "i18n:enums.orderflow_session_reset.none",
                },
                category=FieldCategory.SETTINGS,
                expression_mode=ExpressionMode.FIXED_ONLY,
            ),
        }
