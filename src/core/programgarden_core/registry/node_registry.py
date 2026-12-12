
from typing import Optional, List, Dict, Any, Type
from pydantic import BaseModel, Field

from programgarden_core.nodes.base import BaseNode, NodeCategory, InputPort, OutputPort, ProductScope, BrokerProvider
from programgarden_core.i18n import translate_schema, translate_category, t


class NodeTypeSchema(BaseModel):

    node_type: str = Field(..., description="Node type name")
    display_name: str = Field(..., description="Node display name (i18n key or translated)")
    category: str = Field(..., description="Node category")
    description: Optional[str] = Field(default=None, description="Node description")
    img_url: Optional[str] = Field(default=None, description="Node icon image URL")
    product_scope: str = Field(default="all", description="Product scope: overseas_stock | overseas_futures | all")
    broker_provider: str = Field(default="all", description="Broker provider: ls-sec.co.kr | all")
    inputs: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Input port definitions with display_name",
    )
    outputs: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Output port definitions with display_name",
    )
    config_schema: Dict[str, Any] = Field(
        default_factory=dict,
        description="Simple field metadata for client form rendering. "
                    "Each field contains: type, display_name, description, required, "
                    "category (parameters/settings), expression_mode, etc.",
    )
    display_data_schema: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Schema describing the data structure produced by Display nodes at runtime. "
                    "Properties with 'resolved_by' indicate dynamic field names determined by node settings.",
    )
    connection_rules: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Connection rules for this node (deny_direct_from, required_intermediate, etc.)",
    )
    rate_limit: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Node-level rate limit config (min_interval_sec, max_concurrent, etc.)",
    )

    usage: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            'Shape: - when_to_use: List[str] — concrete scenarios this node is for - when_not_to_use: List[str] — cases where a different node fits better - typical_scenarios: List[str] — 3–5 common workflow patterns'
        ),
    )
    features: Optional[List[str]] = Field(
        default=None,
        description=(
            "Bullet list of strengths / constraints in English. Example: "
            "'Auto-iterates over upstream array output', 'No credential required'."
        ),
    )
    anti_patterns: Optional[List[Dict[str, str]]] = Field(
        default=None,
        description=(
            "Common misuses with alternatives (English). Each entry: "
            "- pattern: str — the misuse\n"
            "- reason: str — why it is wrong\n"
            "- alternative: str — the correct approach (another node / expression)"
        ),
    )
    examples: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description=(
            "Executable full workflow examples (2–3 per node) authored in "
            "English. Each entry: title / description / workflow_snippet "
            "(complete dict with nodes, edges, credentials, bindings) / "
            "expected_output. The workflow_snippet MUST pass "
            "WorkflowExecutor.validate()."
        ),
    )
    node_guide: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Text-oriented guide complementing examples (English). Shape:\n"
            "- input_handling: str — how inputs are supplied "
            "(direct / `{{ nodes.X.Y }}` / auto-iterate / credential)\n"
            "- output_consumption: str — output shape + how downstream nodes bind\n"
            "- common_combinations: List[str] — frequently paired node chains\n"
            "- pitfalls: List[str] — connection caveats and shape requirements"
        ),
    )
    execution: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            'See the node documentation.'
        ),
    )
    connection: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Built by the core registry from the node's `_connection` ClassVar + its credential field's `credential_types` (locale-independent: both label_ko and label_en are always present). None when the node needs no credential of its own — broker-connected nodes (market data / account / order) inherit their upstream broker's connection and declare nothing. Keys (all present when set): types (== credential_types), purpose (trading|data|ai|notify), need (run|validate|optional; run = needed only to execute, validate = also needed for real-response validation), when (always|auth_required|never; auth_required = only when the node config marks the API authenticated), label_ko, label_en (plain user-facing names), presets (HTTPRequestNode only;"
        ),
    )

    version: str = Field(
        default="1.0.0",
        description=(
            "Per-node SemVer (major.minor.patch). Bump on schema change so "
            "UI clients can detect updated nodes without consulting CHANGELOG."
        ),
    )
    updated_at: str = Field(
        default="2026-05-19",
        description=(
            "ISO 8601 date (YYYY-MM-DD) of the latest schema change for this node."
        ),
    )
    change_note: Optional[str] = Field(
        default=None,
        description=(
            "One-line English summary (≤120 chars) of the latest change. "
            "Null when no recent change worth surfacing. Intended for UI tooltips."
        ),
    )


NODE_METADATA_SCHEMA: Dict[str, Any] = {
    "change_notes": {
        "type": "array",
        "category": "metadata",
        "required": False,
        "runtime_effect": False,
        "display_name": "Change notes",
        "description": (
            'Per-node change-reason log. Each entry explains WHY this node is configured as it is. Metadata only: never executed, so editing it changes nothing at run time.'
        ),
        "item_schema": {
            "at": {"type": "string", "description": "ISO 8601 timestamp"},
            "origin": {"type": "string", "enum": ["investor", "ai"],
                       "description": "Who made the change"},
            "why": {"type": "string",
                    "description": "Free-text reason (never char-truncated)"},
            "change": {"type": "string", "description": 'What changed, e.g. "old -> new"'},
        },
    },
}


class NodeTypeRegistry:

    _instance: Optional["NodeTypeRegistry"] = None
    _registry: Dict[str, Type[BaseNode]] = {}
    _schemas: Dict[str, NodeTypeSchema] = {}
    _community_nodes: Dict[str, Dict[str, Any]] = {}

    def __new__(cls) -> "NodeTypeRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance

    def _initialize(self) -> None:
        from programgarden_core.nodes import (
            StartNode, ThrottleNode, SplitNode, AggregateNode, IfNode,
            OverseasStockBrokerNode, OverseasFuturesBrokerNode,
            OverseasStockMarketDataNode, OverseasStockFundamentalNode,
            OverseasStockHistoricalDataNode,
            OverseasStockRealMarketDataNode,
            OverseasStockSymbolQueryNode,
            OverseasFuturesMarketDataNode, OverseasFuturesHistoricalDataNode,
            OverseasFuturesRealMarketDataNode,
            OverseasFuturesOrderFlowNode,
            OverseasFuturesTradeTapeNode,
            OverseasFuturesSymbolQueryNode,
            FuturesContractNode, OverseasFuturesContractInfoNode,
            OverseasStockAccountNode, OverseasStockRealAccountNode, OverseasStockRealOrderEventNode,
            OverseasFuturesAccountNode, OverseasFuturesRealAccountNode, OverseasFuturesRealOrderEventNode,
            OverseasStockOpenOrdersNode, OverseasFuturesOpenOrdersNode, OverseasFuturesOrderableQuantityNode,
            KoreaStockBrokerNode,
            KoreaStockAccountNode, KoreaStockOpenOrdersNode,
            KoreaStockMarketDataNode, KoreaStockFundamentalNode,
            KoreaStockHistoricalDataNode, KoreaStockSymbolQueryNode,
            KoreaStockRankingNode, OverseasStockRankingNode,
            KoreaStockRealMarketDataNode, KoreaStockRealAccountNode, KoreaStockRealOrderEventNode,
            KoreaStockNewOrderNode, KoreaStockModifyOrderNode, KoreaStockCancelOrderNode,
            SQLiteNode, HTTPRequestNode, FieldMappingNode, CodeNode,
            WatchlistNode, MarketUniverseNode, ScreenerNode, SymbolFilterNode, ExclusionListNode,
            ScheduleNode, TradingHoursFilterNode, SessionGateNode,
            ConditionNode, LogicNode,
            PositionSizingNode, PortfolioNode,
            OverseasStockNewOrderNode, OverseasStockModifyOrderNode, OverseasStockCancelOrderNode,
            OverseasFuturesNewOrderNode, OverseasFuturesModifyOrderNode, OverseasFuturesCancelOrderNode,
            TableDisplayNode, LineChartNode, MultiLineChartNode,
            CandlestickChartNode, BarChartNode, SummaryDisplayNode,
            BacktestEngineNode, BenchmarkCompareNode,
            LLMModelNode, AIAgentNode,
        )

        node_classes = [
            StartNode, ThrottleNode, SplitNode, AggregateNode, IfNode,
            OverseasStockBrokerNode, OverseasFuturesBrokerNode,
            OverseasStockMarketDataNode, OverseasStockFundamentalNode,
            OverseasStockHistoricalDataNode,
            OverseasStockRealMarketDataNode,
            OverseasStockSymbolQueryNode,
            OverseasFuturesMarketDataNode, OverseasFuturesHistoricalDataNode,
            OverseasFuturesRealMarketDataNode,
            OverseasFuturesOrderFlowNode,
            OverseasFuturesTradeTapeNode,
            OverseasFuturesSymbolQueryNode,
            FuturesContractNode, OverseasFuturesContractInfoNode,
            OverseasStockAccountNode, OverseasStockRealAccountNode, OverseasStockRealOrderEventNode,
            OverseasFuturesAccountNode, OverseasFuturesRealAccountNode, OverseasFuturesRealOrderEventNode,
            OverseasStockOpenOrdersNode, OverseasFuturesOpenOrdersNode, OverseasFuturesOrderableQuantityNode,
            KoreaStockBrokerNode,
            KoreaStockAccountNode, KoreaStockOpenOrdersNode,
            KoreaStockMarketDataNode, KoreaStockFundamentalNode,
            KoreaStockHistoricalDataNode, KoreaStockSymbolQueryNode,
            KoreaStockRankingNode, OverseasStockRankingNode,
            KoreaStockRealMarketDataNode, KoreaStockRealAccountNode, KoreaStockRealOrderEventNode,
            KoreaStockNewOrderNode, KoreaStockModifyOrderNode, KoreaStockCancelOrderNode,
            SQLiteNode, HTTPRequestNode, FieldMappingNode, CodeNode,
            WatchlistNode, MarketUniverseNode, ScreenerNode, SymbolFilterNode, ExclusionListNode,
            ScheduleNode, TradingHoursFilterNode, SessionGateNode,
            ConditionNode, LogicNode,
            PositionSizingNode, PortfolioNode,
            OverseasStockNewOrderNode, OverseasStockModifyOrderNode, OverseasStockCancelOrderNode,
            OverseasFuturesNewOrderNode, OverseasFuturesModifyOrderNode, OverseasFuturesCancelOrderNode,
            TableDisplayNode, LineChartNode, MultiLineChartNode,
            CandlestickChartNode, BarChartNode, SummaryDisplayNode,
            BacktestEngineNode, BenchmarkCompareNode,
            LLMModelNode, AIAgentNode,
        ]

        for node_class in node_classes:
            self.register(node_class)

    def register_community(
        self,
        node_class: Type[BaseNode],
        source: str = "community",
        trust_level: str = "community",
    ) -> None:
        type_name = node_class.__name__

        if type_name in self._registry:
            raise ValueError(f"Node type '{type_name}' already exists in registry")

        self.register(node_class)

        self._community_nodes[type_name] = {
            "source": source,
            "trust_level": trust_level,
        }

    def is_community(self, node_type: str) -> bool:
        return node_type in self._community_nodes

    def get_community_info(self, node_type: str) -> Optional[Dict[str, Any]]:
        return self._community_nodes.get(node_type)

    def list_community_nodes(self, source: Optional[str] = None) -> List[str]:
        if source:
            return [
                name for name, info in self._community_nodes.items()
                if info["source"] == source
            ]
        return list(self._community_nodes.keys())

    def register(self, node_class: Type[BaseNode]) -> None:
        import typing
        from typing import get_origin, get_args
        
        type_name = node_class.__name__

        self._registry[type_name] = node_class

        init_kwargs: Dict[str, Any] = {"id": "__schema__", "type": type_name}
        
        for field_name, field_info in node_class.model_fields.items():
            if field_name in {"id", "type", "category", "position", "config", "description", "change_notes"}:
                continue
            if field_info.is_required():
                annotation = field_info.annotation
                origin = get_origin(annotation)
                args = get_args(annotation)
                
                if origin is typing.Literal:
                    init_kwargs[field_name] = args[0] if args else "__schema__"
                elif annotation == str:
                    init_kwargs[field_name] = "__schema__"
                elif annotation == int:
                    init_kwargs[field_name] = 0
                elif annotation == float:
                    init_kwargs[field_name] = 0.0
                elif annotation == bool:
                    init_kwargs[field_name] = False
                elif origin is list:
                    init_kwargs[field_name] = []
                elif origin is dict or annotation is dict:
                    init_kwargs[field_name] = {}
                else:
                    init_kwargs[field_name] = "__schema__"
        
        instance = node_class.model_construct(**init_kwargs)
        
        description = instance.description if hasattr(instance, 'description') and instance.description else node_class.__doc__
        
        img_url = getattr(node_class, '_img_url', None)
        if not img_url:
            category_icons = {
                "infra": "https://cdn-icons-png.flaticon.com/512/2099/2099058.png",
                "realtime": "https://cdn-icons-png.flaticon.com/512/2972/2972531.png",
                "data": "https://cdn-icons-png.flaticon.com/512/2906/2906274.png",
                "account": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
                "symbol": "https://cdn-icons-png.flaticon.com/512/3135/3135706.png",
                "trigger": "https://cdn-icons-png.flaticon.com/512/2972/2972185.png",
                "condition": "https://cdn-icons-png.flaticon.com/512/1828/1828643.png",
                "risk": "https://cdn-icons-png.flaticon.com/512/2345/2345338.png",
                "order": "https://cdn-icons-png.flaticon.com/512/3144/3144456.png",
                "messaging": "https://cdn-icons-png.flaticon.com/512/3239/3239952.png",
                "display": "https://cdn-icons-png.flaticon.com/512/2920/2920349.png",
                "backtest": "https://cdn-icons-png.flaticon.com/512/2920/2920244.png",
                "job": "https://cdn-icons-png.flaticon.com/512/1087/1087815.png",
                "ai": "https://cdn-icons-png.flaticon.com/512/4712/4712139.png",
            }
            cat_value = instance.category.value if hasattr(instance.category, 'value') else instance.category
            img_url = category_icons.get(cat_value, "https://cdn-icons-png.flaticon.com/512/2099/2099058.png")
        
        product_scope = getattr(node_class, '_product_scope', ProductScope.ALL)
        broker_provider = getattr(node_class, '_broker_provider', BrokerProvider.ALL)
        product_scope_value = product_scope.value if hasattr(product_scope, 'value') else str(product_scope)
        broker_provider_value = broker_provider.value if hasattr(broker_provider, 'value') else str(broker_provider)

        config_schema = self._build_config_schema(node_class, type_name)

        connection = self._build_connection(node_class, config_schema)

        display_data_schema = getattr(node_class, '_display_data_schema', None)

        connection_rules_raw = getattr(node_class, '_connection_rules', [])
        serialized_connection_rules = [
            rule.model_dump() for rule in connection_rules_raw
        ]

        rate_limit_config = getattr(node_class, '_rate_limit', None)
        serialized_rate_limit = rate_limit_config.model_dump() if rate_limit_config else None

        inputs = self._serialize_ports(instance.get_inputs(), type_name)
        outputs = self._serialize_ports(instance.get_outputs(), type_name)

        display_name = f"i18n:nodes.{type_name}.name"

        schema = NodeTypeSchema(
            node_type=type_name,
            display_name=display_name,
            category=instance.category.value if hasattr(instance.category, 'value') else instance.category,
            description=description,
            img_url=img_url,
            product_scope=product_scope_value,
            broker_provider=broker_provider_value,
            inputs=inputs,
            outputs=outputs,
            config_schema=config_schema,
            display_data_schema=display_data_schema,
            connection=connection,
            connection_rules=serialized_connection_rules,
            rate_limit=serialized_rate_limit,
            usage=getattr(node_class, "_usage", None),
            features=getattr(node_class, "_features", None),
            anti_patterns=getattr(node_class, "_anti_patterns", None),
            examples=getattr(node_class, "_examples", None),
            node_guide=getattr(node_class, "_node_guide", None),
            version=getattr(node_class, "_version", "1.0.0"),
            updated_at=getattr(node_class, "_updated_at", "2026-05-19"),
            change_note=getattr(node_class, "_change_note", None),
        )
        self._schemas[type_name] = schema

    def _serialize_ports(self, ports: List, node_type: str) -> List[Dict[str, Any]]:
        result = []
        for port in ports:
            port_dict = port.model_dump(exclude_none=True)

            if not port_dict.get("display_name"):
                port_dict["display_name"] = f"i18n:ports.{port.name}"

            result.append(port_dict)

        return result

    _CONNECTION_PURPOSES = ("trading", "data", "ai", "notify")
    _CONNECTION_NEEDS = ("run", "validate", "optional")
    _CONNECTION_WHENS = ("always", "auth_required", "never")
    _CONNECTION_MISSINGS = ("draft", "block", "ask")

    def _build_connection(
        self, node_class: Type[BaseNode], config_schema: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        decl = getattr(node_class, "_connection", None)
        if not decl:
            return None

        cred_types: List[str] = []
        for field_cfg in config_schema.values():
            if not isinstance(field_cfg, dict):
                continue
            for ct in field_cfg.get("credential_types") or []:
                if ct not in cred_types:
                    cred_types.append(ct)

        label_key = decl.get("label_key", "")
        return {
            "types": cred_types,
            "purpose": decl["purpose"],
            "need": decl["need"],
            "when": decl["when"],
            "label_ko": t(label_key, "ko") if label_key else "",
            "label_en": t(label_key, "en") if label_key else "",
            "presets": [dict(p) for p in decl.get("presets", [])],
            "missing": decl["missing"],
        }

    def _build_config_schema(self, node_class: Type[BaseNode], node_type: str) -> Dict[str, Any]:
        if not hasattr(node_class, 'get_field_schema'):
            return {}

        field_schemas = node_class.get_field_schema()
        if not field_schemas:
            return {}

        config_schema: Dict[str, Any] = {}

        for name, fs in field_schemas.items():
            try:
                config_schema[name] = fs.to_config_dict(node_type)
            except Exception as e:
                config_schema[name] = {
                    "type": "string",
                    "display_name": name.replace("_", " ").title(),
                    "required": False,
                    "category": "parameters",
                    "expression_mode": "both",
                    "error": str(e),
                }

        return config_schema

    def get(self, node_type: str) -> Optional[Type[BaseNode]]:
        return self._registry.get(node_type)

    def get_schema(self, node_type: str, locale: Optional[str] = None) -> Optional[NodeTypeSchema]:
        schema = self._schemas.get(node_type)
        if schema and locale:
            schema_dict = schema.model_dump()
            translated = translate_schema(schema_dict, locale=locale)
            return NodeTypeSchema(**translated)
        return schema

    def connection_declaration(self, node_type: str) -> Optional[Dict[str, Any]]:
        schema = self._schemas.get(node_type)
        if schema is None or schema.connection is None:
            return None
        conn = dict(schema.connection)
        conn["types"] = list(conn.get("types", []))
        conn["presets"] = [dict(p) for p in conn.get("presets", [])]
        return conn

    def list_types(self, category: Optional[str] = None) -> List[str]:
        if category:
            return [
                name for name, schema in self._schemas.items()
                if schema.category == category
            ]
        return list(self._registry.keys())

    def list_schemas(self, category: Optional[str] = None, locale: Optional[str] = None, product_scope: Optional[str] = None) -> List[NodeTypeSchema]:
        schemas = [
            schema for schema in self._schemas.values()
            if (not category or schema.category == category)
            and (not product_scope or schema.product_scope == product_scope or schema.product_scope == "all")
        ]
        
        if locale:
            translated_schemas = []
            for schema in schemas:
                schema_dict = schema.model_dump()
                translated = translate_schema(schema_dict, locale=locale)
                translated_schemas.append(NodeTypeSchema(**translated))
            return translated_schemas
        
        return schemas

    def node_metadata_schema(self) -> Dict[str, Any]:
        import copy
        return copy.deepcopy(NODE_METADATA_SCHEMA)

    def list_categories(self, locale: Optional[str] = None) -> List[Dict[str, Any]]:
        category_counts: Dict[str, int] = {}
        for schema in self._schemas.values():
            cat = schema.category
            category_counts[cat] = category_counts.get(cat, 0) + 1

        result = []
        for cat, count in sorted(category_counts.items()):
            if locale:
                cat_info = translate_category(cat, locale)
                cat_info["count"] = count
            else:
                cat_info = {
                    "id": cat,
                    "name": NodeCategory(cat).name if cat in [e.value for e in NodeCategory] else cat,
                    "description": "",
                    "count": count,
                }
            result.append(cat_info)
        
        return result

    def create_node(self, node_type: str, **kwargs) -> BaseNode:
        node_class = self.get(node_type)
        if not node_class:
            raise ValueError(f"Unknown node type: {node_type}")
        return node_class(**kwargs)
