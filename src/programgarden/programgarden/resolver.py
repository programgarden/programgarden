
import logging
from typing import Optional, List, Dict, Any, Set, Tuple

_BROKER_NODE_BY_SCOPE: Dict[str, str] = {
    "overseas_stock": "OverseasStockBrokerNode",
    "overseas_futures": "OverseasFuturesBrokerNode",
    "korea_stock": "KoreaStockBrokerNode",
}

from programgarden_core import (
    ErrorCode,
    ErrorInfo,
    ErrorLocation,
    ValidationLimits,
    ValidationResult,
    build_error,
    suggest_close_match,
    NODE_METADATA_KEYS as _NODE_METADATA_KEYS,
)


def items_binding_suggestion(node: Dict[str, Any], workflow: Dict[str, Any], plugin_schema: Any = None) -> str:
    node_id = node.get("id")
    hist_ids = [
        str(edge.get("from", "")).split(".")[0]
        for edge in (workflow.get("edges") or [])
        if isinstance(edge, dict) and str(edge.get("to", "")).split(".")[0] == node_id
    ]
    types = {n.get("id"): n.get("type") for n in (workflow.get("nodes") or []) if isinstance(n, dict)}
    hist_ids = [h for h in hist_ids if str(types.get(h) or "").endswith("HistoricalDataNode")]
    hist = hist_ids[0] if len(hist_ids) == 1 else "<history>"
    hist_node = next((n for n in (workflow.get("nodes") or []) if isinstance(n, dict) and n.get("id") == hist), {})
    hist_symbols = hist_node.get("symbols")
    if isinstance(hist_symbols, list) and len(hist_symbols) >= 2 and "{{" not in str(hist_symbols):
        n_symbols = "several"
    elif isinstance(hist_symbols, list) and len(hist_symbols) == 1 and "{{" not in str(hist_symbols):
        n_symbols = "one"
    else:
        n_symbols = "unknown"
    required = list(getattr(plugin_schema, "required_fields", None) or ["symbol", "exchange", "date", "close"])
    category = str(getattr(getattr(plugin_schema, "category", None), "value", getattr(plugin_schema, "category", "")))
    required_data = list(getattr(plugin_schema, "required_data", None) or [])
    if category == "position" and "data" not in required_data:
        parents = [
            str(edge.get("from", "")).split(".")[0]
            for edge in (workflow.get("edges") or [])
            if isinstance(edge, dict) and str(edge.get("to", "")).split(".")[0] == node_id
        ]
        accounts = [a for a in parents if str(types.get(a) or "").endswith("AccountNode")]
        account = accounts[0] if len(accounts) == 1 else "<account>"
        return (
            "This holdings plugin reads one row per held position through 'items': items: "
            f"{{from: '{{{{ nodes.{account}.positions }}}}', extract: {{symbol: '{{{{ row.symbol }}}}', "
            "exchange: '{{ row.exchange }}', close: '{{ row.current_price }}', "
            "quantity: '{{ row.quantity }}'}}. Every per-position field reads '{{ row.<field> }}' "
            "(a position has current_price, not close/date). "
            f"This plugin needs extract keys: {', '.join(required)}. "
            "For TrailingStop, 'N% below the high' is fields.trail_percent (price_gap_percent only "
            "re-prices unfilled orders). The legacy 'data' / 'params' fields are not used."
        )
    per_bar = [f for f in required if f not in ("symbol", "exchange")] or ["date", "close"]
    row_fields = ", ".join(f"{f}: '{{{{ row.{f} }}}}'" for f in per_bar)
    one = (
        f"One symbol: items: {{from: '{{{{ nodes.{hist}.value.time_series }}}}', extract: "
        f"{{symbol: '{{{{ nodes.{hist}.value.symbol }}}}', exchange: "
        f"'{{{{ nodes.{hist}.value.exchange }}}}', {row_fields}}}}}. "
    )
    several = (
        f"Several symbols in {hist}: items: {{from: "
        f"\"{{{{ nodes.{hist}.values.flatten('time_series') }}}}\", extract: "
        f"{{symbol: '{{{{ row.symbol }}}}', exchange: '{{{{ row.exchange }}}}', {row_fields}}}}} "
        "(one flat bar list; each row keeps its symbol). "
    )
    shapes = one if n_symbols == "one" else several if n_symbols == "several" else one + several
    return (
        "Indicator plugins read bars through 'items': 'from' must be the BAR LIST and every per-bar "
        "field must read the per-row variable '{{ row.<field> }}' (an extract entry without 'row.' "
        "is read once, not per bar). "
        + shapes +
        "Per symbol (this node iterated over a history's symbols): from: '{{ item.time_series }}', "
        "symbol/exchange: '{{ item.symbol }}' / '{{ item.exchange }}', per-bar fields still "
        "'{{ row.<field> }}'. "
        f"This plugin needs extract keys: {', '.join(required)}. "
        f"Never '{{{{ nodes.{hist}.values }}}}' (per-symbol wrappers, no bars) and never "
        "'{{ item.close }}' for a bar field. The legacy 'data' / 'params' fields are not used."
    )

class ResolvedNode:

    def __init__(
        self,
        node_id: str,
        node_type: str,
        category: str,
        config: Dict[str, Any],
        plugin: Optional[Any] = None,
        fields: Optional[Dict[str, Any]] = None,
        product_scope: str = "all",
        broker_provider: str = "all",
    ):
        self.node_id = node_id
        self.node_type = node_type
        self.category = category
        self.config = config
        self.plugin = plugin
        self.fields = fields or {}
        self.product_scope = product_scope
        self.broker_provider = broker_provider

        self.inputs: Dict[str, Any] = {}
        self.outputs: Dict[str, Any] = {}


class ResolvedEdge:

    def __init__(
        self,
        from_node_id: str,
        to_node_id: str,
        edge_type: str = "main",
        from_port: str = None,
    ):
        self.from_node_id = from_node_id
        self.to_node_id = to_node_id
        self.edge_type = edge_type
        self.from_port = from_port

    @property
    def is_dag_edge(self) -> bool:
        return self.edge_type == "main"


class ResolvedWorkflow:

    def __init__(
        self,
        workflow_id: str,
        version: str,
        nodes: Dict[str, ResolvedNode],
        edges: List[ResolvedEdge],
        execution_order: List[str],
        tool_edges: Optional[List[ResolvedEdge]] = None,
        ai_model_edges: Optional[List[ResolvedEdge]] = None,
    ):
        self.workflow_id = workflow_id
        self.version = version
        self.nodes = nodes
        self.edges = edges
        self.execution_order = execution_order
        self.tool_edges = tool_edges or []
        self.ai_model_edges = ai_model_edges or []

    def get_tool_node_ids(self, agent_node_id: str) -> List[str]:
        return [e.from_node_id for e in self.tool_edges if e.to_node_id == agent_node_id]

    def get_ai_model_node_id(self, agent_node_id: str) -> Optional[str]:
        for e in self.ai_model_edges:
            if e.to_node_id == agent_node_id:
                return e.from_node_id
        return None


logger = logging.getLogger("programgarden.resolver")


def normalize_plugin_ref(raw: Any) -> Any:
    if raw is None:
        return None
    text = (raw if isinstance(raw, str) else str(raw)).strip()
    base, sep, version = text.partition("@")
    base, version = base.strip(), version.strip()
    if not sep or not base:
        return text
    return f"{base}@{version}" if version else base


def _futures_plugins_like(plugin_id: str) -> List[str]:
    try:
        from programgarden_core import PluginRegistry
        registry = PluginRegistry()
        schema = registry.get_schema(str(plugin_id).split("@", 1)[0])
        category = getattr(schema, "category", None)
        out = []
        for candidate in registry.list_plugins(category=category):
            products = {str(getattr(p, "value", p)) for p in (getattr(candidate, "products", None) or [])}
            if "overseas_futures" in products and candidate.id != plugin_id:
                out.append(candidate.id)
        return sorted(out)
    except Exception:
        return []


class WorkflowResolver:

    def __init__(self):
        pass

    def validate(
        self,
        definition: Dict[str, Any],
        *,
        limits: Optional[ValidationLimits] = None,
        suppress_recommendations: Optional[List[str]] = None,
        expand_cascade: bool = False,
        for_execution: bool = False,
    ) -> ValidationResult:
        from programgarden_core import WorkflowDefinition, NodeTypeRegistry, PluginRegistry
        from programgarden.validation_recommender import (
            finalize_result,
            run_static_recommendation_rules,
        )

        result = ValidationResult()

        try:
            workflow = WorkflowDefinition(**definition)
        except Exception as e:
            result.add(
                build_error(
                    ErrorCode.DEFINITION_PARSE_ERROR,
                    f"Workflow definition failed schema validation: {e}",
                    suggestion="Inspect the offending field path and align it with WorkflowDefinition.",
                    details={"raw_exception": str(e)},
                )
            )
            finalize_result(result, limits=limits, expand_cascade=expand_cascade)
            return result

        for info in workflow.validate_structure():
            result.add(info)

        RESERVED_NODE_IDS = {"nodes", "input", "context"}
        for node in workflow.nodes:
            node_id = node.get("id")
            if node_id in RESERVED_NODE_IDS:
                result.add(
                    build_error(
                        ErrorCode.RESERVED_NODE_ID,
                        f"Node id '{node_id}' is reserved and cannot be used",
                        location=ErrorLocation(node_id=node_id),
                        available_values=sorted(RESERVED_NODE_IDS),
                        suggestion="Rename the node to anything outside the reserved id set.",
                    )
                )

        registry = NodeTypeRegistry()
        known_types: List[str] = sorted(registry.list_types())

        for node in workflow.nodes:
            node_type = node.get("type")
            node_id = node.get("id")

            if registry.get(node_type):
                continue

            result.add(
                build_error(
                    ErrorCode.UNKNOWN_NODE_TYPE,
                    f"Unknown node type '{node_type}'",
                    location=ErrorLocation(node_id=node_id, node_type=node_type),
                    available_values=suggest_close_match(node_type or "", known_types),
                    suggestion=(
                        "FundamentalDataNode (FMP) was removed. For LS overseas-stock PER/EPS, "
                        "use OverseasStockFundamentalNode and rebind its value/values outputs. "
                        "It does not supply financial statements or cash-flow history; "
                        "do not silently substitute missing data."
                        if node_type == "FundamentalDataNode" else
                        "Pick a node type from the registered list."
                    ),
                )
            )

        plugin_registry = PluginRegistry()
        plugin_node_types = {"ConditionNode"}
        all_plugin_ids: List[str] = sorted(
            {getattr(s, "id", "") for s in plugin_registry.list_plugins() if getattr(s, "id", "")}
        )

        for node in workflow.nodes:
            if node.get("type") in plugin_node_types:
                plugin_id = normalize_plugin_ref(node.get("plugin"))
                if not plugin_id:
                    result.add(
                        build_error(
                            ErrorCode.MISSING_PLUGIN,
                            f"Node '{node.get('id')}' must specify a 'plugin' id",
                            location=ErrorLocation(node_id=node.get("id"), node_type=node.get("type")),
                            suggestion="Set the 'plugin' field to a registered plugin id (e.g. 'RSI').",
                        )
                    )
                elif not plugin_registry.get(plugin_id):
                    _base, _, _pinned = str(plugin_id).partition("@")
                    _versions = sorted((getattr(plugin_registry, "_plugins", {}).get(_base) or {}).keys())
                    result.add(
                        build_error(
                            ErrorCode.UNKNOWN_PLUGIN,
                            (f"Plugin '{plugin_id}' is not registered: {_base} has only version(s) "
                             f"{', '.join(_versions)}. The step fails at run time (CONDITION_PLUGIN_NOT_FOUND)."
                             if _pinned and _versions else
                             f"Plugin '{plugin_id}' is not registered (is programgarden-community installed?). "
                             f"The step fails at run time (CONDITION_PLUGIN_NOT_FOUND)."),
                            location=ErrorLocation(
                                node_id=node.get("id"),
                                node_type=node.get("type"),
                                plugin_id=plugin_id,
                            ),
                            available_values=(
                                [f"{_base}@{v}" for v in _versions] if _pinned and _versions
                                else suggest_close_match(plugin_id, all_plugin_ids)
                            ),
                            suggestion=(
                                f"Use '{_base}' (the registered version) or pin a registered version."
                                if _pinned and _versions else
                                "Use a registered plugin id, or install programgarden-community / register the "
                                "plugin manually."
                            ),
                        )
                    )
                else:
                    plugin_schema = plugin_registry.get_schema(plugin_id)
                    required_data = (
                        plugin_schema.required_data if plugin_schema else ["data"]
                    )
                    is_positions_based = (
                        "positions" in required_data and "data" not in required_data
                    )
                    if is_positions_based:
                        if not node.get("positions"):
                            result.add(
                                build_error(
                                    ErrorCode.MISSING_REQUIRED_FIELD,
                                    f"ConditionNode '{node.get('id')}' uses position "
                                    f"plugin '{plugin_id}' but has no 'positions' binding",
                                    location=ErrorLocation(
                                        node_id=node.get("id"),
                                        node_type=node.get("type"),
                                        plugin_id=plugin_id,
                                        field_path="positions",
                                    ),
                                    suggestion=(
                                        "Position-management plugins (StopLoss / "
                                        "ProfitTarget / TrailingStop) read holdings from "
                                        "'positions'. Bind it to an account node's "
                                        "positions output, e.g. positions: "
                                        "'{{ nodes.account.positions }}'. The 'data' / "
                                        "'params' fields are not used here."
                                    ),
                                )
                            )
                    else:
                        items = node.get("items")
                        if (
                            not isinstance(items, dict)
                            or not items.get("from")
                            or not items.get("extract")
                        ):
                            result.add(
                                build_error(
                                    ErrorCode.MISSING_REQUIRED_FIELD,
                                    f"ConditionNode '{node.get('id')}' uses indicator "
                                    f"plugin '{plugin_id}' but has no valid 'items' "
                                    f"binding (items.from + items.extract)",
                                    location=ErrorLocation(
                                        node_id=node.get("id"),
                                        node_type=node.get("type"),
                                        plugin_id=plugin_id,
                                        field_path="items",
                                    ),
                                    suggestion=items_binding_suggestion(
                                        node, definition, plugin_schema
                                    ),
                                )
                            )

        self._validate_connection_rules(workflow, registry, result)

        self._validate_node_broker_compatibility(workflow, registry, result)


        self._validate_edge_references(workflow, result)

        self._validate_expression_references(workflow, result)

        self._validate_credential_references(workflow, result)

        self._validate_code_nodes(workflow, result)

        self._validate_split_nodes(workflow, registry, result)

        self._validate_ai_agent_nodes(workflow, result)

        self._validate_display_columns(workflow, registry, result)

        self._validate_order_enums(workflow, registry, result)
        self._validate_history_bars(workflow, registry, result, for_execution=for_execution)
        self._validate_futures_history_contract(workflow, registry, result)
        self._validate_ranking_nodes(workflow, result)
        self._validate_condition_whole_list_per_item(workflow, result)
        self._validate_futures_only_plugin_products(workflow, result, for_execution=for_execution)
        self._validate_plugin_period_fields(workflow, result, for_execution=for_execution)
        self._validate_exit_threshold_signs(workflow, result, for_execution=for_execution)
        self._log_plugin_fields_out_of_declared_range(workflow)

        for rec in run_static_recommendation_rules(
            workflow,
            registry,
            suppress=suppress_recommendations,
        ):
            result.add_static_recommendation(rec)

        self._attach_inline_recommendations(result, workflow)

        finalize_result(result, limits=limits, expand_cascade=expand_cascade)

        return result

    def _validate_history_bars(self, workflow, registry, result, *, for_execution: bool = False) -> None:
        from programgarden_core.nodes import history_bars

        node_products = {
            "OverseasStockHistoricalDataNode": history_bars.PRODUCT_STOCK,
            "OverseasFuturesHistoricalDataNode": history_bars.PRODUCT_FUTURES,
            "KoreaStockHistoricalDataNode": history_bars.PRODUCT_KOREA,
        }
        for node in workflow.nodes:
            node_type = node.get("type")
            product = node_products.get(node_type)
            if product is None:
                continue
            node_class = registry.get(node_type)
            if node_class is None:
                continue
            self._validate_history_max_pages(node, node_type, result, for_execution=for_execution)
            try:
                history_bars.resolve(
                    product,
                    bar_unit=node.get("bar_unit"),
                    bar_size=node.get("bar_size"),
                    interval=node.get("interval"),
                )
            except history_bars.BarSpecError as exc:
                field_path = "bar_unit" if node.get("bar_unit") else (
                    "bar_size" if node.get("bar_size") is not None else "interval"
                )
                units = history_bars.unit_enum_values(product)
                result.add(build_error(
                    ErrorCode.INVALID_FIELD_ENUM, str(exc),
                    location=ErrorLocation(node_id=node.get("id"), node_type=node_type, field_path=field_path),
                    available_values=units,
                    suggestion=(
                        "Set bar_unit to one of " + ", ".join(units) + " and bar_size to a supported number "
                        "(day/week/month/year use 1; minute uses the product's allowed range)."
                    ),
                ))

    _WHOLE_BAR_PERIOD_FIELDS = {"TurtleBreakout": ("entry_period", "exit_period", "atr_period")}

    @classmethod
    def _validate_plugin_period_fields(cls, workflow, result, *, for_execution: bool = False) -> None:
        from programgarden.executor import INVALID_PERIOD, _period_below_one_bar
        from programgarden_core.models.validation import ErrorSeverity
        for node in workflow.nodes:
            plugin_id = normalize_plugin_ref(node.get("plugin")) if node.get("type") == "ConditionNode" else None
            names = cls._WHOLE_BAR_PERIOD_FIELDS.get(str(plugin_id or "").split("@", 1)[0])
            if not names:
                continue
            fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
            for name in names:
                if name not in fields:
                    continue
                value = fields[name]
                if isinstance(value, str) and "{{" in value:
                    continue
                if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
                    continue
                message = (f"{plugin_id} {name}={value!r} is not a whole number of bars of at least 1 "
                           f"(PLUGIN_PERIOD_NOT_COMPUTABLE): the channel / ATR is computed over the last {name} bars, "
                           f"so this value cannot be computed (0 bars makes the step fail every run).")
                if for_execution:
                    message += (f" This saved automation's step fails on every run ({INVALID_PERIOD}) until it is "
                                f"fixed." if _period_below_one_bar(value) else
                                " This saved automation gets no signal from that step until it is fixed.")
                result.add(build_error(
                    ErrorCode.FIELD_VALUE_OUT_OF_RANGE,
                    message,
                    location=ErrorLocation(node_id=node.get("id"), node_type="ConditionNode",
                                           field_path=f"fields.{name}", plugin_id=plugin_id),
                    suggestion=(f"Write {name} as the whole number of bars the investor asked for (1 or more, e.g. "
                                f"5 for a 5-day channel). Keep the investor's stated period; never replace it with a "
                                f"default — if the request does not say, ask the investor."),
                    details={"reason_code": "PLUGIN_PERIOD_NOT_COMPUTABLE", "plugin": plugin_id, "field": name,
                             "value": value, "minimum": 1},
                    severity=ErrorSeverity.WARNING if for_execution else None,
                ))
        cls._validate_declared_period_fields(workflow, result, for_execution=for_execution)

    @classmethod
    def _validate_declared_period_fields(cls, workflow, result, *, for_execution: bool = False) -> None:
        from programgarden.executor import INVALID_PERIOD, invalid_plugin_periods
        from programgarden_core import PluginRegistry
        from programgarden_core.models.validation import ErrorSeverity
        try:
            import programgarden_community
        except ImportError:
            pass
        registry = PluginRegistry()
        for node in workflow.nodes:
            if node.get("type") != "ConditionNode":
                continue
            if isinstance(node.get("fields"), dict) and node["fields"]:
                authored, where = node["fields"], "fields"
            elif isinstance(node.get("params"), dict):
                authored, where = node["params"], "params"
            else:
                continue
            plugin_id = str(normalize_plugin_ref(node.get("plugin")) or "")
            base = plugin_id.split("@", 1)[0]
            schema = (registry.get_schema(plugin_id) or registry.get_schema(base)) if base else None
            if schema is None:
                continue
            covered = set(cls._WHOLE_BAR_PERIOD_FIELDS.get(base, ())) if where == "fields" else set()
            for name, value in invalid_plugin_periods(schema, authored):
                if name in covered:
                    continue
                message = (f"{plugin_id} {name}={value!r} is not a period of at least 1 bar ({INVALID_PERIOD}): "
                           f"the indicator is computed over the last {name} bars, so 0 or a negative number cannot "
                           f"be computed and would give a meaningless signal.")
                if for_execution:
                    message += (f" This saved automation's step fails on every run ({INVALID_PERIOD}) until it is "
                                f"fixed.")
                result.add(build_error(
                    ErrorCode.FIELD_VALUE_OUT_OF_RANGE,
                    message,
                    location=ErrorLocation(node_id=node.get("id"), node_type="ConditionNode",
                                           field_path=f"{where}.{name}", plugin_id=plugin_id),
                    suggestion=(f"Write {name} as the whole number of bars the investor asked for (1 or more). Keep "
                                f"the investor's stated period; never replace it with a default — if the request does "
                                f"not say, ask the investor."),
                    details={"reason_code": INVALID_PERIOD, "plugin": plugin_id, "field": name, "value": value,
                             "minimum": 1},
                    severity=ErrorSeverity.WARNING if for_execution else None,
                ))

    _EXIT_THRESHOLD_SIGNS = {
        "StopLoss": ("stop_percent", "percent", -1, "ProfitTarget", "target_percent"),
        "ProfitTarget": ("target_percent", "percent", 1, "StopLoss", "stop_percent"),
    }

    @classmethod
    def _validate_exit_threshold_signs(cls, workflow, result, *, for_execution: bool = False) -> None:
        from programgarden_core.models.validation import ErrorSeverity
        for node in workflow.nodes:
            if node.get("type") != "ConditionNode" or not isinstance(node.get("fields"), dict):
                continue
            plugin_id = str(normalize_plugin_ref(node.get("plugin")) or "").split("@", 1)[0]
            rule = cls._EXIT_THRESHOLD_SIGNS.get(plugin_id)
            if rule is None:
                continue
            field, alias, sign, mirror, mirror_field = rule
            fields = node["fields"]
            name = field if field in fields else (alias if alias in fields else None)
            if name is None:
                continue
            raw = fields[name]
            if isinstance(raw, bool) or (isinstance(raw, str) and "{{" in raw):
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            if (sign < 0 and value < 0) or (sign > 0 and value > 0):
                continue
            size = abs(value)
            size_text = f"{size:g}" if size else "the investor's percent"
            if sign < 0:
                what = f"StopLoss {name}={raw!r} is not a loss line (it must be below 0)"
                why = ("the stop fires when the position's P&L falls to this percent, so 0 or a positive value can "
                       "never fire on a loss — the step fails on every run")
                how = (f"For a stop at a {size_text}% loss write {field}: -{size_text}. If the investor asked to sell "
                       f"at a {size_text}% GAIN, replace this step with {mirror} and {mirror_field}: {size_text}.")
            else:
                what = f"ProfitTarget {name}={raw!r} is not a profit target (it must be above 0)"
                why = ("the target fires when the position's P&L rises to this percent, so 0 or a negative value "
                       "can never fire on a gain — the step fails on every run")
                how = (f"For a target at a {size_text}% gain write {field}: {size_text}. If the investor asked to "
                       f"sell at a {size_text}% LOSS, replace this step with {mirror} and {mirror_field}: "
                       f"-{size_text}.")
            message = f"{what} (EXIT_THRESHOLD_SIGN): {why}."
            if for_execution:
                message += " This saved automation's step keeps failing until it is fixed."
            result.add(build_error(
                ErrorCode.FIELD_VALUE_OUT_OF_RANGE,
                message,
                location=ErrorLocation(node_id=node.get("id"), node_type="ConditionNode",
                                       field_path=f"fields.{name}", plugin_id=plugin_id),
                suggestion=how,
                details={"reason_code": "EXIT_THRESHOLD_SIGN", "plugin": plugin_id, "field": name, "value": raw,
                         "required_sign": "negative" if sign < 0 else "positive",
                         "mirror_plugin": mirror, "mirror_field": mirror_field},
                severity=ErrorSeverity.WARNING if for_execution else None,
            ))

    @staticmethod
    def _log_plugin_fields_out_of_declared_range(workflow) -> None:
        from programgarden_core import PluginRegistry
        try:
            import programgarden_community
        except ImportError:
            pass
        registry = PluginRegistry()
        for node in workflow.nodes:
            if node.get("type") != "ConditionNode" or not isinstance(node.get("fields"), dict):
                continue
            plugin_id = str(normalize_plugin_ref(node.get("plugin")) or "").split("@", 1)[0]
            schema = registry.get_schema(plugin_id) if plugin_id else None
            specs = getattr(schema, "fields_schema", None) or {}
            for name, value in node["fields"].items():
                spec = specs.get(name)
                if not isinstance(spec, dict) or isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                low, high, low_x, high_x = spec.get("ge"), spec.get("le"), spec.get("gt"), spec.get("lt")
                if ((low is not None and value < low) or (high is not None and value > high)
                        or (low_x is not None and value <= low_x) or (high_x is not None and value >= high_x)):
                    logger.warning(
                        "PLUGIN_FIELD_OUT_OF_DECLARED_RANGE plugin=%s field=%s value=%r ge=%s gt=%s le=%s lt=%s "
                        "node_id=%s workflow_id=%s", plugin_id, name, value, low, low_x, high, high_x,
                        node.get("id"), getattr(workflow, "id", None),
                    )

    @staticmethod
    def _validate_futures_only_plugin_products(workflow, result, *, for_execution: bool = False) -> None:
        from programgarden.executor import FUTURES_UNSUPPORTED_REASONS, futures_only_unsupported_plugin
        from programgarden_core.models.validation import ErrorSeverity
        node_types = [n.get("type") for n in workflow.nodes]
        for node in workflow.nodes:
            if node.get("type") != "ConditionNode":
                continue
            plugin_id = normalize_plugin_ref(node.get("plugin"))
            declared = futures_only_unsupported_plugin(node_types, plugin_id)
            if declared is None:
                continue
            alternatives = _futures_plugins_like(plugin_id)
            why = FUTURES_UNSUPPORTED_REASONS.get(str(plugin_id).split("@", 1)[0])
            message = (f"Plugin {plugin_id} supports {', '.join(declared)} only, and every broker in this workflow is "
                       f"overseas futures (PLUGIN_PRODUCT_UNSUPPORTED): "
                       + (why if why else "a plugin runs only on the products it is built for — on futures it can "
                          "misread a position (a long-only rule reads a short as a long and sells into it)."))
            if for_execution:
                message += " This saved automation keeps running that step as before; replace the plugin."
            result.add(build_error(
                ErrorCode.PLUGIN_PRODUCT_UNSUPPORTED,
                message,
                location=ErrorLocation(node_id=node.get("id"), node_type="ConditionNode", field_path="plugin",
                                       plugin_id=plugin_id),
                suggestion=(("Replace TrailingStop with DynamicStopLoss and set trailing: true (it protects a futures "
                             "long AND short)" if str(plugin_id).split("@", 1)[0] == "TrailingStop" else
                             "Use a plugin whose products include overseas_futures")
                            + (f" (same kind: {', '.join(alternatives[:8])})" if alternatives else "") + "."),
                available_values=alternatives or None,
                details={"reason_code": "PLUGIN_PRODUCT_UNSUPPORTED", "plugin": plugin_id,
                         "declared_products": declared, "workflow_products": ["overseas_futures"]},
                severity=ErrorSeverity.WARNING if for_execution else None,
            ))

    @staticmethod
    def _validate_history_max_pages(node, node_type, result, *, for_execution: bool = False) -> None:
        from programgarden.executor import HISTORY_MAX_PAGES_LIMIT
        raw = node.get("max_pages")
        if raw is None or isinstance(raw, bool):
            return
        try:
            pages = int(raw)
        except (TypeError, ValueError):
            return
        if pages <= HISTORY_MAX_PAGES_LIMIT:
            return
        from programgarden_core.models.validation import ErrorSeverity
        details = {"reason_code": "HISTORY_MAX_PAGES_TOO_LARGE", "value": pages, "limit": HISTORY_MAX_PAGES_LIMIT}
        message = (f"max_pages={pages} is above the limit {HISTORY_MAX_PAGES_LIMIT} (HISTORY_MAX_PAGES_TOO_LARGE): "
                   f"each page adds up to 500 bars per symbol.")
        if for_execution:
            details["clamped_to"] = HISTORY_MAX_PAGES_LIMIT
            message += f" This saved automation runs with max_pages={HISTORY_MAX_PAGES_LIMIT}."
        result.add(build_error(
            ErrorCode.FIELD_VALUE_OUT_OF_RANGE,
            message,
            location=ErrorLocation(node_id=node.get("id"), node_type=node_type, field_path="max_pages"),
            suggestion=(f"Lower max_pages to {HISTORY_MAX_PAGES_LIMIT} or less (default 10), or narrow the period "
                        "(start_date / end_date) or use a larger bar size."),
            details=details,
            severity=ErrorSeverity.WARNING if for_execution else None,
        ))

    def _validate_futures_history_contract(self, workflow, registry, result) -> None:
        from programgarden.futures_history import validate_adjust

        node_type = "OverseasFuturesHistoricalDataNode"
        node_class = registry.get(node_type)
        if node_class is None:
            return
        for node in workflow.nodes:
            if node.get("type") != node_type:
                continue
            try:
                validate_adjust(node.get("adjust", False))
            except ValueError as exc:
                result.add(build_error(
                    ErrorCode.INVALID_FIELD_ENUM, str(exc),
                    location=ErrorLocation(node_id=node.get("id"), node_type=node_type, field_path="adjust"),
                    available_values=["false"],
                    suggestion="Keep adjust=false; only exact-contract prices are implemented.",
                ))

    def _validate_condition_whole_list_per_item(self, workflow, result) -> None:
        from programgarden_core import ErrorSeverity

        try:
            from programgarden.executor import WorkflowJob

            def edge_dict(edge) -> Dict[str, Any]:
                if isinstance(edge, dict):
                    return edge
                out = {"from": getattr(edge, "from_node", "") or "", "to": getattr(edge, "to_node", "") or ""}
                port = getattr(edge, "from_port", None)
                if port:
                    out["from_port"] = port
                return out

            definition = {"nodes": [n for n in workflow.nodes if isinstance(n, dict)],
                          "edges": [edge_dict(e) for e in (workflow.edges or [])]}
            kinds = WorkflowJob.whole_array_condition_kinds(definition)
        except Exception:
            return
        for node_id, kind in kinds.items():
            if kind != WorkflowJob.WHOLE_ARRAY_ALWAYS_REPEATS:
                continue
            result.add(build_error(
                ErrorCode.CONDITION_WHOLE_LIST_PER_ITEM,
                (f"'{node_id}' runs once per element (its items read {{{{ item }}}} / {{{{ index }}}}) but items.from "
                 "reads the whole flattened list, so every run judges every symbol: the same signal and order repeat "
                 "once per symbol"),
                severity=ErrorSeverity.WARNING,
                location=ErrorLocation(node_id=node_id, node_type="ConditionNode", field_path="items"),
                suggestion=("Either read every symbol at once — keep items.from on the flattened list and read each "
                            "field as {{ row.<field> }} (no {{ item }} / {{ index }} in items; runs once"
                            ") — or read one symbol per run: items.from {{ item.time_series }} with the history edge "
                            "on from_port 'values'."),
            ))

    def _validate_ranking_nodes(self, workflow, result) -> None:
        from programgarden.ranking_nodes import (
            KOREA_MARKET_CODES, KOREA_RANKING_TRS, OVERSEAS_MARKET_CODES, OVERSEAS_RANK_CODES,
            RankingNodeError, korea_ranking_request, overseas_ranking_request,
        )

        checks = {
            "KoreaStockRankingNode": (korea_ranking_request, list(KOREA_RANKING_TRS), list(KOREA_MARKET_CODES)),
            "OverseasStockRankingNode": (overseas_ranking_request, list(OVERSEAS_RANK_CODES), list(OVERSEAS_MARKET_CODES)),
        }
        for node in workflow.nodes:
            node_type = node.get("type")
            if node_type not in checks:
                continue
            build, ranking_types, markets = checks[node_type]
            try:
                build(node)
            except RankingNodeError as exc:
                message = str(exc)
                field_path = (
                    "limit" if "limit" in message
                    else "ranking_type" if "ranking_type" in message
                    else "market"
                )
                available = {
                    "ranking_type": ranking_types,
                    "market": markets,
                    "limit": ["1-100"],
                }[field_path]
                result.add(build_error(
                    ErrorCode.INVALID_FIELD_ENUM, message,
                    location=ErrorLocation(node_id=node.get("id"), node_type=node_type, field_path=field_path),
                    available_values=available,
                    suggestion=(
                        "Use a listed literal value. market_cap ranks one market at a time "
                        "(KOSPI or KOSDAQ); limit is a whole number from 1 to 100."
                    ),
                ))

    def _validate_order_enums(self, workflow, registry, result) -> None:
        from programgarden_core.models.field_binding import ExpressionMode

        for node in workflow.nodes:
            node_type = node.get("type", "")
            if not node_type.endswith(("NewOrderNode", "ModifyOrderNode", "CancelOrderNode")):
                continue
            node_class = registry.get(node_type)
            if node_class is None:
                continue
            for name, field in node_class.get_field_schema().items():
                if (
                    name not in {"price_type", "order_type"}
                    or name not in node
                    or field.expression_mode != ExpressionMode.FIXED_ONLY
                    or not field.enum_values
                    or node[name] in field.enum_values
                ):
                    continue
                result.add(build_error(
                    ErrorCode.INVALID_FIELD_ENUM,
                    f"Order field '{name}' requires a fixed value from its enum.",
                    location=ErrorLocation(
                        node_id=node.get("id"), node_type=node_type, field_path=name,
                    ),
                    available_values=field.enum_values,
                    suggestion=(
                        "Use a listed literal value. Put an order's numeric price in "
                        "order.price, not price_type or order_type."
                    ),
                ))

    def _attach_inline_recommendations(self, result: ValidationResult, workflow) -> None:
        from programgarden.validation_recommender import (
            make_expression_port_typo_rec,
            make_broker_product_mismatch_rec,
        )

        node_ids = [n.get("id") for n in workflow.nodes if isinstance(n, dict) and n.get("id")]

        for info in result.errors:
            code = info.code.value if hasattr(info.code, "value") else info.code
            if code == ErrorCode.INVALID_EXPRESSION_REF.value:
                ref_id = None
                expr = info.location.expression or ""
                import re as _re
                m = _re.search(r"nodes\.(\w+)", expr)
                if m:
                    ref_id = m.group(1)
                if ref_id:
                    info.recommendations.append(
                        make_expression_port_typo_rec(
                            ref_id=ref_id,
                            candidates=node_ids,
                            location=info.location,
                        )
                    )
            elif code == ErrorCode.INCOMPATIBLE_BROKER_PROVIDER.value:
                required = info.details.get("required_provider")
                if required and info.location.node_id and info.location.node_type:
                    info.recommendations.append(
                        make_broker_product_mismatch_rec(
                            node_id=info.location.node_id,
                            node_type=info.location.node_type,
                            required_provider=required,
                        )
                    )

    def _validate_connection_rules(
        self,
        workflow,
        registry,
        result: ValidationResult,
    ) -> None:
        from programgarden_core.models.edge import EdgeType
        from programgarden_core.models.connection_rule import ConnectionSeverity

        node_id_to_type_map = {
            node.get("id"): node.get("type")
            for node in workflow.nodes
        }

        from programgarden_core import ErrorSeverity
        from programgarden_core.i18n.translator import t as _i18n_t

        def _resolve_i18n(value):
            if isinstance(value, str) and value.startswith("i18n:"):
                return _i18n_t(value[len("i18n:"):], locale="en")
            return value

        for idx, edge in enumerate(workflow.edges):
            if edge.edge_type != EdgeType.MAIN:
                continue

            target_node_type = node_id_to_type_map.get(edge.to_node_id)
            source_node_type = node_id_to_type_map.get(edge.from_node_id)

            if not target_node_type or not source_node_type:
                continue

            target_node_class = registry.get(target_node_type)
            if not target_node_class:
                continue

            connection_rules = getattr(target_node_class, '_connection_rules', [])
            for rule in connection_rules:
                if source_node_type in rule.deny_direct_from:
                    resolved_reason = _resolve_i18n(rule.reason)
                    resolved_rule_suggestion = _resolve_i18n(getattr(rule, "suggestion", None))

                    message_parts = [
                        f"Direct connection blocked: '{edge.from_node_id}' "
                        f"({source_node_type}) -> '{edge.to_node_id}' ({target_node_type})"
                    ]
                    if resolved_reason:
                        message_parts.append(resolved_reason)

                    suggestion: Optional[str] = resolved_rule_suggestion
                    if not suggestion and rule.required_intermediate:
                        suggestion = (
                            f"Insert a {rule.required_intermediate} node between source and target."
                        )

                    severity = (
                        ErrorSeverity.ERROR
                        if rule.severity == ConnectionSeverity.ERROR
                        else ErrorSeverity.WARNING
                    )
                    result.add(
                        build_error(
                            ErrorCode.CONNECTION_RULE_VIOLATION,
                            ". ".join(message_parts),
                            location=ErrorLocation(
                                node_id=edge.to_node_id,
                                node_type=target_node_type,
                                edge_index=idx,
                                edge_from=edge.from_node_id,
                                edge_to=edge.to_node_id,
                            ),
                            suggestion=suggestion,
                            severity=severity,
                            details={
                                "source_node_id": edge.from_node_id,
                                "source_node_type": source_node_type,
                                "target_node_type": target_node_type,
                                "required_intermediate": rule.required_intermediate,
                                "reason": resolved_reason,
                            },
                        )
                    )

    @staticmethod
    def _is_broker_node(registry, node_type: str) -> bool:
        schema = registry.get_schema(node_type)
        if not schema:
            return False
        outputs = schema.outputs or []
        return any(
            (o.get("type") if isinstance(o, dict) else getattr(o, "type", "")) == "broker_connection"
            for o in outputs
        )

    def _validate_edge_references(
        self,
        workflow,
        result: ValidationResult,
    ) -> None:
        from programgarden_core import NodeTypeRegistry
        from programgarden_core.models.edge import EdgeType

        node_ids = {n.get("id") for n in workflow.nodes}
        node_type_by_id = {n.get("id"): n.get("type") for n in workflow.nodes}
        registry = NodeTypeRegistry()

        for idx, edge in enumerate(workflow.edges):
            from_raw = getattr(edge, "from_node", "") or ""
            to_raw = getattr(edge, "to_node", "") or ""

            from_id = from_raw.split(".")[0] if from_raw else ""
            to_id = to_raw.split(".")[0] if to_raw else ""

            if from_id and from_id not in node_ids:
                result.add(
                    build_error(
                        ErrorCode.INVALID_EDGE_REF,
                        f"Edge 'from' references non-existent node '{from_id}'",
                        location=ErrorLocation(
                            edge_index=idx,
                            edge_from=from_raw,
                            edge_to=to_raw,
                        ),
                        available_values=sorted(nid for nid in node_ids if nid),
                        suggestion="Update edge.from to reference an existing node id.",
                    )
                )
            if to_id and to_id not in node_ids:
                result.add(
                    build_error(
                        ErrorCode.INVALID_EDGE_REF,
                        f"Edge 'to' references non-existent node '{to_id}'",
                        location=ErrorLocation(
                            edge_index=idx,
                            edge_from=from_raw,
                            edge_to=to_raw,
                        ),
                        available_values=sorted(nid for nid in node_ids if nid),
                        suggestion="Update edge.to to reference an existing node id.",
                    )
                )

            from_port = getattr(edge, "from_port", None)
            if from_id and from_id in node_ids and from_port:
                source_type = node_type_by_id.get(from_id)
                schema = registry.get_schema(source_type) if source_type else None
                if schema:
                    output_names: List[str] = []
                    for out in (schema.outputs or []):
                        if isinstance(out, dict):
                            name = out.get("name")
                        else:
                            name = getattr(out, "name", None)
                        if name:
                            output_names.append(name)
                    if output_names and from_port not in output_names:
                        result.add(
                            build_error(
                                ErrorCode.INVALID_EDGE_PORT,
                                f"Edge from_port '{from_port}' is not an output of node '{from_id}' ({source_type})",
                                location=ErrorLocation(
                                    node_id=from_id,
                                    node_type=source_type,
                                    edge_index=idx,
                                    edge_from=from_raw,
                                    edge_to=to_raw,
                                    output_port=from_port,
                                ),
                                available_values=suggest_close_match(from_port, output_names) or sorted(output_names),
                                suggestion="Pick an output port that exists on the source node.",
                            )
                        )

            edge_type = getattr(edge, "edge_type", None)
            edge_type_str = edge_type.value if hasattr(edge_type, "value") else str(edge_type) if edge_type else "main"

            if edge_type_str == EdgeType.AI_MODEL.value:
                source_type = node_type_by_id.get(from_id)
                target_type = node_type_by_id.get(to_id)
                if from_id and source_type and source_type != "LLMModelNode":
                    result.add(
                        build_error(
                            ErrorCode.INVALID_AI_MODEL_EDGE,
                            f"ai_model edge source must be LLMModelNode, got '{source_type}'",
                            location=ErrorLocation(
                                node_id=from_id,
                                node_type=source_type,
                                edge_index=idx,
                                edge_from=from_raw,
                                edge_to=to_raw,
                            ),
                            suggestion="Connect an LLMModelNode as the ai_model edge source.",
                        )
                    )
                if to_id and target_type and target_type != "AIAgentNode":
                    result.add(
                        build_error(
                            ErrorCode.INVALID_AI_MODEL_EDGE,
                            f"ai_model edge target must be AIAgentNode, got '{target_type}'",
                            location=ErrorLocation(
                                node_id=to_id,
                                node_type=target_type,
                                edge_index=idx,
                                edge_from=from_raw,
                                edge_to=to_raw,
                            ),
                            suggestion="ai_model edges feed an AIAgentNode. Use edge_type='main' for other targets.",
                        )
                    )

            elif edge_type_str == EdgeType.TOOL.value:
                source_type = node_type_by_id.get(from_id)
                target_type = node_type_by_id.get(to_id)
                if from_id and source_type:
                    source_cls = registry.get(source_type)
                    is_tool = bool(source_cls and source_cls.is_tool_enabled()) if source_cls else False
                    if not is_tool:
                        result.add(
                            build_error(
                                ErrorCode.INVALID_TOOL_EDGE,
                                f"tool edge source '{source_type}' is not tool-enabled (is_tool_enabled() returns False)",
                                location=ErrorLocation(
                                    node_id=from_id,
                                    node_type=source_type,
                                    edge_index=idx,
                                    edge_from=from_raw,
                                    edge_to=to_raw,
                                ),
                                suggestion="Only tool-enabled nodes (MarketDataNode, AccountNode, ConditionNode etc.) can be registered as AI Agent tools.",
                            )
                        )
                if to_id and target_type and target_type != "AIAgentNode":
                    result.add(
                        build_error(
                            ErrorCode.INVALID_TOOL_EDGE,
                            f"tool edge target must be AIAgentNode, got '{target_type}'",
                            location=ErrorLocation(
                                node_id=to_id,
                                node_type=target_type,
                                edge_index=idx,
                                edge_from=from_raw,
                                edge_to=to_raw,
                            ),
                            suggestion="tool edges register a node as an AI Agent tool. The target must be an AIAgentNode.",
                        )
                    )

    def _validate_expression_references(
        self,
        workflow,
        result: ValidationResult,
    ) -> None:
        import json
        import re
        from programgarden_core import ErrorSeverity, NodeTypeRegistry

        node_ids = {n.get("id") for n in workflow.nodes}
        node_type_by_id = {n.get("id"): n.get("type") for n in workflow.nodes}
        registry = NodeTypeRegistry()

        code_node_ports_by_id: Dict[str, List[str]] = {}
        for n in workflow.nodes:
            if n.get("type") == "CodeNode":
                outs = n.get("outputs") or []
                names = [o.get("name") for o in outs if isinstance(o, dict) and o.get("name")]
                code_node_ports_by_id[n.get("id")] = names or ["result"]

        nodes_by_id = {n.get("id"): n for n in workflow.nodes}
        incoming_by_id: Dict[str, List[Tuple[str, Optional[str]]]] = {}
        for edge in workflow.edges:
            from_raw = getattr(edge, "from_node", "") or ""
            to_raw = getattr(edge, "to_node", "") or ""
            if from_raw and to_raw:
                incoming_by_id.setdefault(to_raw.split(".")[0], []).append(
                    (from_raw.split(".")[0], getattr(edge, "from_port", None)))
        _never_iterate_sources = ("AccountNode", "BrokerNode")
        _never_iterate_types = {"StartNode", "ScheduleNode", "SessionGateNode", "TradingHoursFilterNode"}

        def _history_runs_once_with_many(hist_id: str) -> Optional[Tuple[str, bool]]:
            node = nodes_by_id.get(hist_id) or {}
            if not str(node.get("type") or "").endswith("HistoricalDataNode"):
                return None
            if node.get("symbol") not in (None, "", [], {}):
                return None
            symbols = node.get("symbols")
            if isinstance(symbols, list):
                shape, certain = (f"{len(symbols)} listed symbols" if len(symbols) >= 2 else None), True
            elif isinstance(symbols, str) and "{{" in symbols:
                shape, certain = f"symbols {symbols.strip()}", False
            else:
                shape, certain = None, False
            if shape is None:
                return None
            for from_id, from_port in incoming_by_id.get(hist_id, []):
                if from_port and from_port not in ("output", "true", "false", "result"):
                    return None
                from_type = str(node_type_by_id.get(from_id) or "")
                if not (from_type.endswith(_never_iterate_sources) or from_type in _never_iterate_types):
                    return None
            return shape, certain

        def _history_loops_per_symbol(hist_id: str) -> bool:
            node = nodes_by_id.get(hist_id) or {}
            if not str(node.get("type") or "").endswith("HistoricalDataNode"):
                return False
            symbol = node.get("symbol")
            text = json.dumps(symbol, ensure_ascii=False, default=str) if not isinstance(symbol, str) else symbol
            return "{{ item" in text or "{{item" in text

        chain_methods = {
            "all", "first", "last", "count",
            "filter", "map", "pluck", "flatten",
            "sum", "avg", "mean", "median", "min", "max",
            "stdev", "variance",
            "unique", "sort_by", "sort", "limit", "offset",
            "head", "tail",
        }

        def _port_names_for(node_type: str, ref_id: Optional[str] = None) -> Optional[List[str]]:
            if ref_id is not None and ref_id in code_node_ports_by_id:
                return code_node_ports_by_id[ref_id]
            if not node_type:
                return None
            schema = registry.get_schema(node_type)
            if schema:
                names: Set[str] = set()
                for out in (schema.outputs or []):
                    if isinstance(out, dict):
                        nm = out.get("name")
                    else:
                        nm = getattr(out, "name", None)
                    if nm:
                        names.add(nm)
                names.discard("")
                return sorted(names) if names else None
            return None

        def _extract_field_names(outputs: Any, port_name: str) -> Optional[List[str]]:
            for out in (outputs or []):
                if isinstance(out, dict):
                    nm = out.get("name")
                    fields = out.get("fields")
                else:
                    nm = getattr(out, "name", None)
                    fields = getattr(out, "fields", None)
                if nm != port_name:
                    continue
                if not fields:
                    return None
                names: Set[str] = set()
                for f in fields:
                    if isinstance(f, dict):
                        fn = f.get("name")
                    else:
                        fn = getattr(f, "name", None)
                    if fn:
                        names.add(fn)
                return sorted(names) if names else None
            return None

        def _field_names_for(node_type: str, port_name: str) -> Optional[List[str]]:
            if not node_type or not port_name:
                return None
            schema = registry.get_schema(node_type)
            if schema:
                return _extract_field_names(schema.outputs, port_name)
            return None

        _SCALAR_CLASS = {
            "number": "num", "integer": "num", "int": "num",
            "float": "num", "decimal": "num",
            "string": "str", "str": "str",
            "boolean": "bool", "bool": "bool",
        }

        def _scalar_class(type_str: Any) -> Optional[str]:
            if not type_str:
                return None
            return _SCALAR_CLASS.get(str(type_str).strip().lower())

        def _extract_field_type(outputs: Any, port_name: str, field_name: str) -> Optional[str]:
            for out in (outputs or []):
                if isinstance(out, dict):
                    nm = out.get("name")
                    fields = out.get("fields")
                else:
                    nm = getattr(out, "name", None)
                    fields = getattr(out, "fields", None)
                if nm != port_name:
                    continue
                for f in (fields or []):
                    if isinstance(f, dict):
                        fn, ft = f.get("name"), f.get("type")
                    else:
                        fn, ft = getattr(f, "name", None), getattr(f, "type", None)
                    if fn == field_name:
                        return ft
            return None

        def _output_field_type(node_type: str, port_name: str, field_name: str) -> Optional[str]:
            if not node_type:
                return None
            schema = registry.get_schema(node_type)
            if schema:
                return _extract_field_type(schema.outputs, port_name, field_name)
            return None

        def _consuming_scalar_class(node_type: str, field_key: str) -> Optional[str]:
            node_class = registry.get(node_type) if node_type else None
            if node_class is None:
                return None
            try:
                fs = node_class.get_field_schema()
            except Exception:
                return None
            sch = fs.get(field_key) if isinstance(fs, dict) else None
            if sch is None:
                return None
            expected = getattr(sch, "expected_type", None)
            if expected is not None:
                exp_s = str(expected).strip().lower()
                if exp_s in ("any", ""):
                    return None
                cls = _scalar_class(exp_s)
                return cls
            ftype = getattr(sch, "type", None)
            ftype = getattr(ftype, "value", ftype)
            return _scalar_class(ftype)

        _whole_expr = re.compile(r"^\s*\{\{\s*nodes\.[\w.]+\s*\}\}\s*$")

        expr_pattern = re.compile(r"\{\{\s*nodes\.(\w+)((?:\.\w+)*)\s*(\()?")
        skip_keys = {"id", "type", "category", "position"} | _NODE_METADATA_KEYS

        def _history_value_checks(ref_id: str, ref_text: str, attrs: List[str], is_call: bool, node_id: str,
                                  field_path: str, value: str, source_type: Any, *, loop_only: bool = False) -> bool:
            attr = attrs[0] if attrs else ""
            if (attr == "value" and len(attrs) >= 2 and attrs[1] not in chain_methods
                    and not (is_call and len(attrs) == 2) and _history_loops_per_symbol(ref_id)):
                result.add(
                    build_error(
                        ErrorCode.INVALID_EXPRESSION_REF,
                        f"'{ref_id}' ({source_type}) runs once per symbol (symbol: {{{{ item }}}}); after the "
                        f"loop its 'value' is a LIST with one entry per symbol, so 'value.{attrs[1]}' reads "
                        "nothing",
                        severity=ErrorSeverity.WARNING,
                        location=ErrorLocation(
                            node_id=node_id,
                            node_type=node_type_by_id.get(node_id),
                            field_path=field_path,
                            expression=value,
                            output_port=attr,
                        ),
                        suggestion=(
                            f"In a step that runs per symbol read {{{{ item.{attrs[1]} }}}}; for every symbol at "
                            f"once read {{{{ {ref_text}.value.flatten('time_series') }}}} with {{{{ row.symbol }}}}."
                        ),
                    )
                )
            many = _history_runs_once_with_many(ref_id) if attr == "value" and not loop_only else None
            if not many:
                return False
            shape, certain = many
            result.add(
                build_error(
                    ErrorCode.INVALID_EXPRESSION_REF,
                    f"'{ref_id}' ({source_type}) fetches several symbols in one run ({shape}); its 'value' "
                    + ("port holds ONE symbol and is empty with 2+ symbols, so this binding would read nothing"
                       if certain else
                       "port holds ONE symbol and is empty whenever this resolves to 2+ symbols"),
                    severity=None if certain else ErrorSeverity.WARNING,
                    location=ErrorLocation(
                        node_id=node_id,
                        node_type=node_type_by_id.get(node_id),
                        field_path=field_path,
                        expression=value,
                        output_port=attr,
                    ),
                    available_values=["values"],
                    suggestion=(
                        f"Bind {{{{ {ref_text}.values.flatten('time_series') }}}} and read symbol/exchange "
                        "per bar as {{ row.symbol }} / {{ row.exchange }} (works for 1..N symbols)."
                    ),
                )
            )
            return True

        bracket_ref_pattern = re.compile(
            r"\{\{\s*nodes\s*(?:\.\s*(?P<dot>\w+)|\[\s*(?P<q>['\"])(?P<bid>[^'\"]+)(?P=q)\s*\])"
            r"(?P<path>(?:\s*(?:\.\s*\w+|\[\s*['\"]\w+['\"]\s*\]))*)\s*(?P<call>\()?")
        segment_pattern = re.compile(r"\.\s*(\w+)|\[\s*['\"](\w+)['\"]\s*\]")
        _re_dotted_value = re.compile(r"\s*\.\s*\w+")

        def find_refs(value, node_id: str, field_path: str):
            if isinstance(value, str):
                for match in expr_pattern.finditer(value):
                    ref_id = match.group(1)
                    path_str = match.group(2) or ""
                    is_call = match.group(3) == "("
                    attrs = [a for a in path_str.split(".") if a]

                    if ref_id not in node_ids:
                        result.add(
                            build_error(
                                ErrorCode.INVALID_EXPRESSION_REF,
                                f"Expression references non-existent node '{ref_id}'",
                                location=ErrorLocation(
                                    node_id=node_id,
                                    field_path=field_path,
                                    expression=value,
                                ),
                                available_values=suggest_close_match(ref_id, sorted(nid for nid in node_ids if nid))
                                or sorted(nid for nid in node_ids if nid),
                                suggestion="Update the expression to reference an existing node id.",
                            )
                        )
                        continue

                    if not attrs:
                        continue

                    attr = attrs[0]
                    is_port_method = is_call and len(attrs) == 1
                    if attr in chain_methods or is_port_method:
                        continue

                    source_type = node_type_by_id.get(ref_id)
                    ports = _port_names_for(source_type, ref_id)
                    if ports is not None and attr not in ports:
                        result.add(
                            build_error(
                                ErrorCode.INVALID_EXPRESSION_REF,
                                f"Expression port '{attr}' is not an output of node '{ref_id}' ({source_type})",
                                location=ErrorLocation(
                                    node_id=node_id,
                                    node_type=node_type_by_id.get(node_id),
                                    field_path=field_path,
                                    expression=value,
                                    output_port=attr,
                                ),
                                available_values=suggest_close_match(attr, ports) or sorted(ports),
                                suggestion="Pick an output port that exists on the source node (or use a chaining method like .filter()/.first()).",
                            )
                        )
                        continue

                    if _history_value_checks(ref_id, f"nodes.{ref_id}", attrs, is_call, node_id, field_path, value,
                                             source_type):
                        continue

                    if len(attrs) < 2:
                        continue
                    is_nested_method = is_call and len(attrs) == 2
                    if is_nested_method:
                        continue
                    nested = attrs[1]
                    field_names = _field_names_for(source_type, attr)
                    field_exists = (
                        field_names is None
                        or nested in field_names
                        or nested.startswith("_")
                    )
                    if not field_exists:
                        result.add(
                            build_error(
                                ErrorCode.INVALID_EXPRESSION_REF,
                                f"Expression field '{nested}' is not a declared field of "
                                f"port '{attr}' on node '{ref_id}' ({source_type})",
                                location=ErrorLocation(
                                    node_id=node_id,
                                    node_type=node_type_by_id.get(node_id),
                                    field_path=field_path,
                                    expression=value,
                                    output_port=attr,
                                ),
                                available_values=suggest_close_match(nested, field_names) or sorted(field_names),
                                suggestion=(
                                    f"Pick a field that exists on '{attr}' "
                                    "(see OutputPort.fields in the node schema)."
                                ),
                            )
                        )
                        continue

                    if (
                        field_names is not None
                        and not is_call
                        and len(attrs) == 2
                        and "." not in field_path
                        and "[" not in field_path
                        and _whole_expr.match(value)
                    ):
                        consumer_type = node_type_by_id.get(node_id)
                        cin = _consuming_scalar_class(consumer_type, field_path)
                        if cin in ("num", "bool"):
                            out_type = _output_field_type(source_type, attr, nested)
                            cout = _scalar_class(out_type)
                            if cout is not None and cout != cin:
                                result.add(
                                    build_error(
                                        ErrorCode.INVALID_FIELD_TYPE,
                                        f"Field '{field_path}' on node '{node_id}' "
                                        f"({consumer_type}) expects a {cin} value, but "
                                        f"the expression reads '{attr}.{nested}' from "
                                        f"'{ref_id}' ({source_type}) which is declared "
                                        f"{out_type}.",
                                        location=ErrorLocation(
                                            node_id=node_id,
                                            node_type=consumer_type,
                                            field_path=field_path,
                                            expression=value,
                                            output_port=attr,
                                        ),
                                        suggestion=(
                                            f"'{field_path}' 필드에는 {cin} 타입 값이 필요합니다. "
                                            f"'{ref_id}' 노드의 '{attr}.{nested}' 출력은 타입이 달라 "
                                            f"맞지 않습니다 — 타입이 호환되는 출력 필드로 바꾸세요."
                                        ),
                                        details={
                                            "consumer_field": field_path,
                                            "consumer_class": cin,
                                            "ref_node_id": ref_id,
                                            "ref_port": attr,
                                            "ref_field": nested,
                                            "ref_field_type": out_type,
                                        },
                                    )
                                )
                for match in bracket_ref_pattern.finditer(value):
                    if "[" not in match.group(0):
                        continue
                    loop_only = bool(match.group("dot") and _re_dotted_value.match(match.group("path") or ""))
                    ref_id = match.group("dot") or match.group("bid")
                    if ref_id not in node_ids:
                        continue
                    attrs = [a or b for a, b in segment_pattern.findall(match.group("path") or "")]
                    q = match.group("q")
                    ref_text = f"nodes.{ref_id}" if match.group("dot") else f"nodes[{q}{ref_id}{q}]"
                    _history_value_checks(ref_id, ref_text, attrs, match.group("call") == "(", node_id, field_path,
                                          value, node_type_by_id.get(ref_id), loop_only=loop_only)
            elif isinstance(value, dict):
                for k, v in value.items():
                    find_refs(v, node_id, f"{field_path}.{k}")
            elif isinstance(value, list):
                for i, v in enumerate(value):
                    find_refs(v, node_id, f"{field_path}[{i}]")

        for node in workflow.nodes:
            node_id = node.get("id", "")
            for key, value in node.items():
                if key in skip_keys:
                    continue
                find_refs(value, node_id, key)

    _CODE_NODE_CRED_KEYWORDS = frozenset({
        "appkey", "appsecret", "secret", "secretkey", "password", "passwd",
        "token", "credential", "credentials", "apikey", "api_key", "privatekey",
    })

    def _iter_binding_exprs(self, value):
        import re
        _pat = re.compile(r"\{\{\s*(.+?)\s*\}\}")
        if isinstance(value, str):
            for m in _pat.finditer(value):
                yield m.group(1)
        elif isinstance(value, dict):
            for v in value.values():
                yield from self._iter_binding_exprs(v)
        elif isinstance(value, list):
            for v in value:
                yield from self._iter_binding_exprs(v)

    def _validate_code_nodes(self, workflow, result: ValidationResult) -> None:
        import ast
        import re

        types = {"object", "array", "string", "number", "integer", "boolean", "null", "any"}


        def fail(code, message, field, node_id, suggestion=None, **extra):
            result.add(build_error(
                code, message, location=ErrorLocation(node_id=node_id, node_type="CodeNode", field_path=field, **extra),
                suggestion=suggestion))


        for node in workflow.nodes:
            if node.get("type") != "CodeNode":
                continue
            node_id = node.get("id")
            ports, seen = node.get("outputs", []), set()
            for port in ports if isinstance(ports, list) else [None]:
                name = port.get("name") if isinstance(port, dict) else None
                kind = port.get("type", "any") if isinstance(port, dict) else None
                if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                    problem = "outputs must be a list of {name, type} objects whose names are identifiers"
                elif name in seen:
                    problem = f"output port '{name}' is declared twice"
                elif not isinstance(kind, str) or kind not in types:
                    problem = f"output port '{name}' has an unsupported type"
                else:
                    seen.add(name)
                    continue
                fail(ErrorCode.INVALID_FIELD_TYPE, f"CodeNode '{node_id}' {problem}.", "outputs", node_id)
                break
            if node.get("credential_id"):
                fail(ErrorCode.CODE_NODE_FORBIDDEN, f"CodeNode '{node_id}' must not reference a credential_id.", None, node_id)
            code = node.get("code", "")
            try:
                if not isinstance(code, str) or not code.strip():
                    raise SyntaxError("the code is empty")
                tree = ast.parse(code)
                compile(tree, f"<code:{node_id}>", "exec")
            except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
                fail(ErrorCode.CODE_NODE_SYNTAX_ERROR, f"CodeNode syntax error: {exc}", "code", node_id)
            else:
                if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "execute" for n in tree.body):
                    fail(ErrorCode.CODE_NODE_NO_EXECUTE, "CodeNode code must define a function named 'execute'.", "code", node_id)
            for field in ("data", "params"):
                for expr in self._iter_binding_exprs(node.get(field)):
                    if self._CODE_NODE_CRED_KEYWORDS & set(re.split(r"[^A-Za-z0-9_]+", expr.lower())):
                        fail(ErrorCode.CODE_NODE_FORBIDDEN,
                             f"CodeNode '{node_id}' input '{field}' references a credential-like binding ('{expr}').",
                             field, node_id, expression="{{ " + expr + " }}")

    _SPLIT_SCALAR_OUTPUT_TYPES = frozenset({
        "signal", "boolean", "integer", "number", "float", "string",
        "broker_connection",
    })

    def _validate_split_nodes(self, workflow, registry, result: ValidationResult) -> None:
        split_nodes = [
            n for n in workflow.nodes
            if isinstance(n, dict) and n.get("type") == "SplitNode"
        ]
        if not split_nodes:
            return
        node_type_by_id = {
            n.get("id"): n.get("type") for n in workflow.nodes if isinstance(n, dict)
        }
        aggregate_ids: Set[str] = {
            n.get("id") for n in workflow.nodes
            if isinstance(n, dict) and n.get("type") == "AggregateNode"
        }
        adjacency: Dict[str, List[str]] = {}
        incoming: Dict[str, List[str]] = {}
        for edge in workflow.edges:
            to_raw = getattr(edge, "to_node", "") or ""
            from_raw = getattr(edge, "from_node", "") or ""
            to_id = to_raw.split(".")[0] if to_raw else ""
            from_id = from_raw.split(".")[0] if from_raw else ""
            if to_id:
                incoming.setdefault(to_id, []).append(from_id)
            if from_id and to_id:
                adjacency.setdefault(from_id, []).append(to_id)

        def _reaches_aggregate(start: Optional[str]) -> bool:
            if not start:
                return False
            seen: Set[str] = set()
            queue: List[str] = [start]
            while queue:
                cur = queue.pop(0)
                if cur in seen:
                    continue
                seen.add(cur)
                for nxt in adjacency.get(cur, []):
                    if nxt in aggregate_ids:
                        return True
                    queue.append(nxt)
            return False

        _known_array_ports = {
            "array", "symbols", "values", "data", "items",
            "held_symbols", "positions", "open_orders",
        }

        def _count_array_ports(src_type: Optional[str]) -> int:
            if not src_type:
                return 0
            schema = registry.get_schema(src_type)
            if schema is None:
                return 0
            n = 0
            for out in (schema.outputs or []):
                name = out.get("name") if isinstance(out, dict) else getattr(out, "name", None)
                if name in _known_array_ports:
                    n += 1
            return n

        def _may_produce_list(src_type: Optional[str]) -> bool:
            if not src_type or src_type == "CodeNode":
                return True
            schema = registry.get_schema(src_type)
            if schema is None:
                return True
            ports = list(schema.outputs or [])
            if not ports:
                return True
            for out in ports:
                ptype = out.get("type") if isinstance(out, dict) else getattr(out, "type", None)
                if ptype not in self._SPLIT_SCALAR_OUTPUT_TYPES:
                    return True
            return False

        for node in split_nodes:
            sid = node.get("id")
            if not _reaches_aggregate(sid):
                result.add(
                    build_error(
                        ErrorCode.MISSING_REQUIRED_FIELD,
                        (
                            f"SplitNode '{sid}' has no reachable AggregateNode. The engine "
                            f"only runs a SplitNode's per-item branch when a paired "
                            f"AggregateNode is reachable from it — without one the branch "
                            f"never executes (the node stays pending) and every downstream "
                            f"`{{{{ nodes.{sid}.item }}}}` resolves empty (silent count:0)."
                        ),
                        location=ErrorLocation(node_id=sid, node_type="SplitNode", field_path=None),
                        suggestion=(
                            "Add an AggregateNode downstream of this split's branch (so it is "
                            "reachable from the SplitNode), which recollects the per-item "
                            "results. If you only ever have a single value, DELETE the "
                            "SplitNode and bind that value directly on the downstream node."
                        ),
                    )
                )
                continue
            array_cfg = node.get("array")
            has_array_binding = (
                (isinstance(array_cfg, str) and "{{" in array_cfg)
                or (isinstance(array_cfg, list) and len(array_cfg) > 0)
            )
            if has_array_binding:
                continue
            srcs = incoming.get(sid, [])
            ambiguous = [
                s for s in srcs if _count_array_ports(node_type_by_id.get(s)) >= 2
            ]
            if ambiguous:
                amb_type = node_type_by_id.get(ambiguous[0]) or "?"
                result.add(
                    build_error(
                        ErrorCode.MISSING_REQUIRED_FIELD,
                        (
                            f"SplitNode '{sid}' 의 상류 '{ambiguous[0]}'({amb_type})는 여러 배열을 "
                            f"출력한다(held_symbols/positions/open_orders 등). 엔진은 어느 배열을 "
                            f"분리할지 몰라 런타임에 실패한다 — `array` 를 명시 바인딩해 하나를 "
                            f"골라야 한다."
                        ),
                        location=ErrorLocation(node_id=sid, node_type="SplitNode", field_path="array"),
                        suggestion=(
                            "Bind `array` explicitly to the array you want to split, e.g. "
                            "array: '{{ nodes." + str(ambiguous[0]) + ".held_symbols }}' "
                            "(보유종목) 또는 '{{ nodes." + str(ambiguous[0]) + ".positions }}' (포지션)."
                        ),
                    )
                )
                continue
            if srcs and any(_may_produce_list(node_type_by_id.get(s)) for s in srcs):
                continue
            result.add(
                build_error(
                    ErrorCode.MISSING_REQUIRED_FIELD,
                    (
                        f"SplitNode '{sid}' has no array source. The engine reads the array "
                        f"to split from (1) an explicit `array` binding ({{{{ ... }}}} or a "
                        f"literal list), or (2) an upstream node's list output (ports "
                        f"symbols/values/held_symbols/positions/…). This SplitNode has "
                        f"neither, so it emits zero items and every downstream "
                        f"`{{{{ nodes.{sid}.item }}}}` resolves empty (silent count:0 result)."
                    ),
                    location=ErrorLocation(node_id=sid, node_type="SplitNode", field_path="array"),
                    suggestion=(
                        "Either bind `array` explicitly (e.g. array: "
                        "'{{ nodes.<account>.held_symbols }}') — REQUIRED when the upstream "
                        "exposes several arrays (held_symbols/positions/open_orders), or "
                        "connect an edge from a node that OUTPUTS a single list "
                        "(WatchlistNode/MarketUniverseNode → symbols, ConditionNode → values, "
                        "or a CodeNode returning a list). For a single known symbol, DELETE "
                        "SplitNode and bind that symbol directly on the downstream node."
                    ),
                )
            )

        split_ids: Set[str] = {n.get("id") for n in split_nodes}

        def _has_split_ancestor(start: Optional[str]) -> bool:
            if not start:
                return False
            seen: Set[str] = set()
            queue: List[str] = list(incoming.get(start, []))
            while queue:
                cur = queue.pop(0)
                if cur in seen:
                    continue
                seen.add(cur)
                if cur in split_ids:
                    return True
                queue.extend(incoming.get(cur, []))
            return False

        _RT_MARKET_TYPES = {
            "RealMarketDataNode", "OverseasStockRealMarketDataNode",
            "KoreaStockRealMarketDataNode", "OverseasFuturesRealMarketDataNode",
        }
        symbol_wired: Set[str] = set()
        for edge in workflow.edges:
            to_raw = getattr(edge, "to_node", "") or ""
            if "." in to_raw and to_raw.split(".", 1)[1] == "symbol":
                symbol_wired.add(to_raw.split(".")[0])

        for node in workflow.nodes:
            if not isinstance(node, dict) or node.get("type") not in _RT_MARKET_TYPES:
                continue
            rid = node.get("id")
            sym = node.get("symbol")
            symbol_bound = (
                (isinstance(sym, str) and "{{" in sym)
                or (isinstance(sym, dict) and bool(sym.get("symbol")))
            )
            if symbol_bound or rid in symbol_wired:
                continue
            if _has_split_ancestor(rid):
                result.add(
                    build_error(
                        ErrorCode.MISSING_REQUIRED_FIELD,
                        (
                            f"RealMarketDataNode '{rid}' 는 상류 SplitNode 의 per-item fan-out "
                            f"아래 있는데 `symbol` 이 바인딩되지 않았다. 엔진은 선언된 `symbol` 이 "
                            f"없으면 상류 계좌의 held_symbols 전체로 폴백해 **모든 branch 가 전 종목을 "
                            f"중복 구독**한다 — Split fan-out 이 무의미해지고 '종목별 실시간 행'이 안 된다."
                        ),
                        location=ErrorLocation(
                            node_id=rid, node_type=node.get("type"), field_path="symbol"
                        ),
                        suggestion=(
                            "`symbol` 을 각 branch 의 항목에 바인딩하라: "
                            "symbol: '{{ nodes.<split>.item }}' (per-branch 단일 종목)."
                        ),
                    )
                )

    def _validate_ai_agent_nodes(self, workflow, result: ValidationResult) -> None:
        from programgarden_core.models.edge import EdgeType

        agent_ids = [
            n.get("id")
            for n in workflow.nodes
            if isinstance(n, dict) and n.get("type") == "AIAgentNode"
        ]
        if not agent_ids:
            return
        ai_model_targets: Set[str] = set()
        for edge in workflow.edges:
            edge_type = getattr(edge, "edge_type", None)
            et = (
                edge_type.value if hasattr(edge_type, "value")
                else (str(edge_type) if edge_type else "main")
            )
            if et != EdgeType.AI_MODEL.value:
                continue
            to_raw = getattr(edge, "to_node", "") or ""
            to_id = to_raw.split(".")[0] if to_raw else ""
            if to_id:
                ai_model_targets.add(to_id)

        for aid in agent_ids:
            if aid in ai_model_targets:
                continue
            result.add(
                build_error(
                    ErrorCode.MISSING_REQUIRED_FIELD,
                    f"AIAgentNode '{aid}' has no LLM model connected — it cannot run without "
                    f"one. Connect an LLMModelNode to '{aid}' via an \"ai_model\" edge.",
                    location=ErrorLocation(node_id=aid, node_type="AIAgentNode", field_path="ai_model"),
                    suggestion=(
                        "Add an LLMModelNode and wire it with an ai_model edge, e.g. "
                        f'{{"from": "<llm_node_id>", "to": "{aid}", "edge_type": "ai_model"}}.'
                    ),
                )
            )

    def _validate_display_columns(self, workflow, registry, result: ValidationResult) -> None:
        import re as _re

        VERIFIED_PORTS = {
            ("OverseasStockMarketDataNode", "value"),
            ("OverseasStockMarketDataNode", "values"),
            ("OverseasFuturesMarketDataNode", "value"),
            ("OverseasFuturesMarketDataNode", "values"),
            ("KoreaStockMarketDataNode", "value"),
            ("KoreaStockMarketDataNode", "values"),
            ("WatchlistNode", "symbols"),
            ("MarketUniverseNode", "symbols"),
            ("ScreenerNode", "symbols"),
            ("OverseasStockSymbolQueryNode", "symbols"),
            ("KoreaStockSymbolQueryNode", "symbols"),
            ("OverseasFuturesSymbolQueryNode", "symbols"),
            ("KoreaStockRankingNode", "rankings"),
            ("KoreaStockRankingNode", "symbols"),
            ("OverseasStockRankingNode", "rankings"),
            ("OverseasStockRankingNode", "symbols"),
            ("OverseasStockAccountNode", "positions"),
            ("KoreaStockAccountNode", "positions"),
            ("OverseasFuturesAccountNode", "positions"),
            ("OverseasStockAccountNode", "held_symbols"),
            ("KoreaStockAccountNode", "held_symbols"),
            ("OverseasFuturesAccountNode", "held_symbols"),
            ("OverseasStockRealAccountNode", "positions"),
            ("KoreaStockRealAccountNode", "positions"),
            ("OverseasFuturesRealAccountNode", "positions"),
            ("OverseasStockRealAccountNode", "held_symbols"),
            ("KoreaStockRealAccountNode", "held_symbols"),
            ("OverseasFuturesRealAccountNode", "held_symbols"),
        }

        DISPLAY_TYPES = {"TableDisplayNode", "ChartDisplayNode"}
        nodes_by_id = {
            n.get("id"): n for n in workflow.nodes
            if isinstance(n, dict) and n.get("id")
        }

        for node in workflow.nodes:
            if not isinstance(node, dict) or node.get("type") not in DISPLAY_TYPES:
                continue
            columns = node.get("columns")
            data_expr = node.get("data")
            if not columns or not isinstance(columns, list) or not isinstance(data_expr, str):
                continue

            m = _re.search(r"nodes\.([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)", data_expr)
            if not m:
                continue
            src_id, port = m.group(1), m.group(2)
            src_node = nodes_by_id.get(src_id)
            if not src_node:
                continue
            if (src_node.get("type"), port) not in VERIFIED_PORTS:
                continue

            schema = registry.get_schema(src_node.get("type"))
            if not schema:
                continue
            declared: Set[str] = set()
            for out in (getattr(schema, "outputs", None) or []):
                nm = out.get("name") if isinstance(out, dict) else getattr(out, "name", None)
                if nm != port:
                    continue
                fields = out.get("fields") if isinstance(out, dict) else getattr(out, "fields", None)
                for f in (fields or []):
                    fn = f.get("name") if isinstance(f, dict) else getattr(f, "name", None)
                    if fn:
                        declared.add(fn)
                break
            if not declared:
                continue

            for col in columns:
                key = col.get("key") if isinstance(col, dict) else col
                if not isinstance(key, str) or not key or key in declared:
                    continue
                result.add(
                    build_error(
                        ErrorCode.INVALID_EXPRESSION_REF,
                        f"{node.get('type')} '{node.get('id')}' lists column '{key}', but node "
                        f"'{src_id}' does not output a field with that name on port '{port}'. "
                        f"The column would render as '-' while the workflow still reports success.",
                        location=ErrorLocation(
                            node_id=node.get("id"),
                            node_type=node.get("type"),
                            field_path="columns",
                        ),
                        suggestion=(
                            f"Use one of the fields '{src_id}.{port}' actually outputs: "
                            f"{', '.join(sorted(declared))}."
                        ),
                    )
                )

    def _validate_credential_references(
        self,
        workflow,
        result: ValidationResult,
    ) -> None:
        defined_creds = set()
        for cred in (workflow.credentials or []):
            cid = getattr(cred, "credential_id", None) or (cred.get("credential_id") if isinstance(cred, dict) else None)
            if cid:
                defined_creds.add(cid)

        for node in workflow.nodes:
            cred_id = node.get("credential_id")
            if cred_id and cred_id not in defined_creds:
                result.add(
                    build_error(
                        ErrorCode.UNKNOWN_CREDENTIAL,
                        f"Node '{node.get('id')}' references undefined credential '{cred_id}'",
                        location=ErrorLocation(
                            node_id=node.get("id"),
                            node_type=node.get("type"),
                            credential_id=cred_id,
                        ),
                        available_values=sorted(defined_creds) if defined_creds else None,
                        suggestion="Add a matching credential entry under definition.credentials[] or fix the credential_id.",
                    )
                )

    def _validate_node_broker_compatibility(
        self,
        workflow,
        registry,
        result: ValidationResult,
    ) -> None:
        from programgarden_core.nodes.base import ProductScope, BrokerProvider

        available_brokers: Dict[str, str] = {}
        for node in workflow.nodes:
            node_type = node.get("type")
            node_class = registry.get(node_type)
            if not node_class:
                continue

            scope = getattr(node_class, '_product_scope', ProductScope.ALL)
            if scope == ProductScope.ALL:
                continue

            if self._is_broker_node(registry, node_type):
                provider = getattr(node_class, '_broker_provider', BrokerProvider.ALL)
                available_brokers[scope.value] = provider.value

        for node in workflow.nodes:
            node_type = node.get("type")
            node_class = registry.get(node_type)
            if not node_class:
                continue

            scope = getattr(node_class, '_product_scope', ProductScope.ALL)
            provider = getattr(node_class, '_broker_provider', BrokerProvider.ALL)

            if scope == ProductScope.ALL:
                continue

            if self._is_broker_node(registry, node_type):
                continue

            if scope.value not in available_brokers:
                product_label = scope.value
                broker_node = _BROKER_NODE_BY_SCOPE.get(scope, "OverseasFuturesBrokerNode")
                result.add(
                    build_error(
                        ErrorCode.MISSING_REQUIRED_BROKER,
                        f"Node '{node.get('id')}' ({node_type}) requires a {product_label} broker",
                        location=ErrorLocation(node_id=node.get("id"), node_type=node_type),
                        suggestion=f"Add {broker_node} to the workflow.",
                        details={"product_scope": scope.value, "expected_broker_node": broker_node},
                    )
                )
                continue

            if provider != BrokerProvider.ALL:
                broker_provider_value = available_brokers[scope.value]
                if broker_provider_value != BrokerProvider.ALL.value and broker_provider_value != provider.value:
                    result.add(
                        build_error(
                            ErrorCode.INCOMPATIBLE_BROKER_PROVIDER,
                            (
                                f"Node '{node.get('id')}' ({node_type}) requires "
                                f"broker provider '{provider.value}', but the workflow has "
                                f"'{broker_provider_value}' configured"
                            ),
                            location=ErrorLocation(node_id=node.get("id"), node_type=node_type),
                            available_values=[provider.value, BrokerProvider.ALL.value],
                            suggestion="Switch the broker node to one that matches this node's provider.",
                            details={
                                "required_provider": provider.value,
                                "configured_provider": broker_provider_value,
                                "product_scope": scope.value,
                            },
                        )
                    )

    def resolve(
        self,
        definition: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> Tuple[ResolvedWorkflow, ValidationResult]:
        from programgarden_core import WorkflowDefinition, NodeTypeRegistry, PluginRegistry

        validation = self.validate(definition, for_execution=True)
        if not validation.is_valid:
            return None, validation

        workflow = WorkflowDefinition(**definition)
        context = context or {}

        resolved_nodes: Dict[str, ResolvedNode] = {}
        node_registry = NodeTypeRegistry()
        plugin_registry = PluginRegistry()

        for node_def in workflow.nodes:
            node_id = node_def.get("id")
            node_type = node_def.get("type")
            category = node_def.get("category", "")

            PLUGIN_NODE_TYPES = {"ConditionNode"}

            if node_type in PLUGIN_NODE_TYPES:
                config = {
                    k: v for k, v in node_def.items()
                    if k not in ({"id", "type", "category", "position", "fields"} | _NODE_METADATA_KEYS)
                }
            else:
                config = {
                    k: v for k, v in node_def.items()
                    if k not in ({"id", "type", "category", "position", "plugin"} | _NODE_METADATA_KEYS)
                }

            plugin = None
            fields = {}
            if "plugin" in node_def:
                plugin_id = normalize_plugin_ref(node_def.get("plugin"))
                plugin = plugin_registry.get(plugin_id) if plugin_id else None
                fields = node_def.get("fields", {})

            node_class = node_registry.get(node_type)
            p_scope = "all"
            b_provider = "all"
            if node_class:
                p_scope = getattr(node_class, '_product_scope', None)
                p_scope = p_scope.value if p_scope else "all"
                b_provider = getattr(node_class, '_broker_provider', None)
                b_provider = b_provider.value if b_provider else "all"

            resolved_node = ResolvedNode(
                node_id=node_id,
                node_type=node_type,
                category=category,
                config=config,
                plugin=plugin,
                fields=fields,
                product_scope=p_scope,
                broker_provider=b_provider,
            )
            resolved_nodes[node_id] = resolved_node

        dag_edges: List[ResolvedEdge] = []
        tool_edges: List[ResolvedEdge] = []
        ai_model_edges: List[ResolvedEdge] = []

        for edge in workflow.edges:
            edge_type_str = edge.edge_type.value if hasattr(edge.edge_type, 'value') else str(edge.edge_type)
            resolved_edge = ResolvedEdge(
                from_node_id=edge.from_node_id,
                to_node_id=edge.to_node_id,
                edge_type=edge_type_str,
                from_port=getattr(edge, 'from_port', None),
            )
            if edge.is_dag_edge:
                dag_edges.append(resolved_edge)
            elif edge_type_str == "tool":
                tool_edges.append(resolved_edge)
            elif edge_type_str == "ai_model":
                ai_model_edges.append(resolved_edge)

        execution_order = self._topological_sort(resolved_nodes, dag_edges)

        resolved_workflow = ResolvedWorkflow(
            workflow_id=workflow.id,
            version=workflow.version,
            nodes=resolved_nodes,
            edges=dag_edges,
            execution_order=execution_order,
            tool_edges=tool_edges,
            ai_model_edges=ai_model_edges,
        )

        return resolved_workflow, validation

    def _topological_sort(
        self,
        nodes: Dict[str, ResolvedNode],
        edges: List[ResolvedEdge],
    ) -> List[str]:
        adjacency: Dict[str, List[str]] = {node_id: [] for node_id in nodes}
        dependencies: Dict[str, List[str]] = {node_id: [] for node_id in nodes}
        in_degree: Dict[str, int] = {node_id: 0 for node_id in nodes}

        for edge in edges:
            if edge.from_node_id in adjacency:
                adjacency[edge.from_node_id].append(edge.to_node_id)
            if edge.to_node_id in dependencies:
                dependencies[edge.to_node_id].append(edge.from_node_id)
            if edge.to_node_id in in_degree:
                in_degree[edge.to_node_id] += 1

        visited = set()
        result = []

        def visit(node_id: str) -> None:
            if node_id in visited:
                return
            for dep in dependencies.get(node_id, []):
                visit(dep)
            if node_id not in visited:
                visited.add(node_id)
                result.append(node_id)
            for child in adjacency.get(node_id, []):
                visit(child)

        start_nodes = [n for n, d in in_degree.items() if d == 0]
        for node_id in start_nodes:
            visit(node_id)

        for node_id in nodes:
            if node_id not in visited:
                visit(node_id)

        return result
