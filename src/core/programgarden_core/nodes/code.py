"""CodeNode - custom Python code node (declaration only in the open-source engine).

The node type, its fields and its ports are declared here so a workflow that contains a
CodeNode loads and passes structural validation. Running the node refuses with
"CodeNode runs on the ProgramGarden platform only."
"""

from typing import Optional, List, Literal, Dict, Any, ClassVar, TYPE_CHECKING

from pydantic import Field

if TYPE_CHECKING:
    from programgarden_core.models.field_binding import FieldSchema

from programgarden_core.nodes.base import (
    BaseNode,
    NodeCategory,
    InputPort,
    OutputPort,
)


class CodeNode(BaseNode):
    """Custom Python code node. Declaration and structural validation only; see the module docstring."""

    type: Literal["CodeNode"] = "CodeNode"

    category: NodeCategory = NodeCategory.DATA

    description: str = "i18n:nodes.CodeNode.description"

    _img_url: ClassVar[str] = ""

    code: str = Field(
        default="",
        description="Python source that defines async def execute(data, params, context).",
        json_schema_extra={
            "ui_component": "code_editor",
            "language": "python",
            "help_text": "i18n:fields.CodeNode.code",
        },
    )

    language: Literal["python"] = Field(
        default="python",
        description="Source language. Only 'python' is supported.",
    )

    outputs: List[Dict[str, str]] = Field(
        default_factory=list,
        description=(
            "Output port declarations [{name, type}]. Empty exposes the WHOLE return on result: "
            "return 3 gives result=3; return {'result': 3} gives result={'result': 3}. "
            "With outputs=[{name:'result',type:'number'}], return {'result':3} gives result=3. "
            "Declared ports are consumed downstream by {{ nodes.<id>.<port> }} expressions, "
            "not by typed-port matching; declaring them enables static typo-guarding. "
            "Do NOT name a port 'error' or 'reason': the engine treats a top-level 'error' "
            "value (and a top-level 'reason' of no_symbol/no_price/invalid_input) as a node "
            "failure, so such a port makes a successful return read as an engine error. Put "
            "any status/diagnostic under a differently named port or nested object instead."
        ),
    )

    params: Dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Parameters passed to execute() as `params`. Values are expression-bindable, so this "
            "is also the channel for MULTIPLE upstream inputs: give each upstream its own key "
            '("fgi_value": "{{ nodes.fgi.value }}") and read it with params.get(\'fgi_value\').'
        ),
    )

    data: Optional[Any] = Field(
        default=None,
        description=(
            "Input data passed to execute() as `data` — bind the whole value of ONE upstream. "
            "With 2+ upstreams bind each to its own `params` key instead."
        ),
    )

    _usage: ClassVar[Dict[str, Any]] = {
        "when_to_use": ["Declare custom logic that no existing typed node provides (runs on the ProgramGarden platform)"],
        "when_not_to_use": ["In a workflow that must run on the open-source engine - execution is refused there"],
        "typical_scenarios": ["OverseasStockHistoricalDataNode -> CodeNode -> IfNode"],
    }
    _features: ClassVar[List[str]] = [
        "Declared input data and params, and declared output ports",
        "CodeNode runs on the ProgramGarden platform only.",
    ]
    _anti_patterns: ClassVar[List[Dict[str, str]]] = []
    _examples: ClassVar[List[Dict[str, Any]]] = []
    _node_guide: ClassVar[Dict[str, Any]] = {
        "input_handling": "Bind one upstream value to data, or several to separate params keys.",
        "output_consumption": "Downstream nodes read {{ nodes.<id>.<port> }}; with no declared outputs the port is result.",
        "common_combinations": ["OverseasStockHistoricalDataNode -> CodeNode -> IfNode"],
        "pitfalls": ["The open-source engine refuses to run this node; it validates the declaration only."],
    }

    _inputs: ClassVar[List[InputPort]] = [
        InputPort(name="data", type="any", description="i18n:ports.data", required=False),
        InputPort(name="trigger", type="signal", description="i18n:ports.trigger", required=False),
    ]

    _outputs: ClassVar[List[OutputPort]] = [
        OutputPort(name="result", type="any", description="i18n:outputs.CodeNode.result"),
    ]

    _version: ClassVar[str] = "1.0.2"

    _updated_at: ClassVar[str] = "2026-07-19"

    _change_note: ClassVar[Optional[str]] = "Declaration only in the open-source engine."

    def get_outputs(self) -> List[OutputPort]:
        """Build output ports from the per-instance `outputs` declaration.

        Empty declaration → a single `result` port (whole return value).
        This per-instance shape is what the resolver reads to typo-guard
        `{{ nodes.<id>.<port> }}` bindings.
        """
        declared = self.outputs or []
        ports: List[OutputPort] = []
        for item in declared:
            if isinstance(item, dict) and item.get("name"):
                ports.append(
                    OutputPort(
                        name=str(item["name"]),
                        type=str(item.get("type", "any")),
                        description=item.get("description"),
                    )
                )
        if not ports:
            return [OutputPort(name="result", type="any", description="i18n:outputs.CodeNode.result")]
        return ports

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        from programgarden_core.models.field_binding import (
            FieldSchema,
            FieldType,
            FieldCategory,
            UIComponent,
            ExpressionMode,
        )
        return {
            "code": FieldSchema(
                name="code",
                type=FieldType.STRING,
                description="i18n:fields.CodeNode.code",
                required=True,
                expression_mode=ExpressionMode.FIXED_ONLY,
                category=FieldCategory.PARAMETERS,
                ui_component=UIComponent.CUSTOM_CODE_EDITOR,
                example="async def execute(data, params, context):\n    return data",
                expected_type="str",
                help_text="Define async def execute(data, params, context).",
            ),
            "outputs": FieldSchema(
                name="outputs",
                type=FieldType.ARRAY,
                array_item_type=FieldType.OBJECT,
                description="i18n:fields.CodeNode.outputs",
                required=False,
                expression_mode=ExpressionMode.FIXED_ONLY,
                category=FieldCategory.PARAMETERS,
                default=[],
                example=[{"name": "signal", "type": "string"}, {"name": "score", "type": "number"}],
                expected_type="list[dict]",
                object_schema=[
                    {"name": "name", "type": "STRING", "required": True, "description": "Output port name"},
                    {"name": "type", "type": "STRING", "required": False, "description": "Port type hint (number/string/boolean/object/array/any)"},
                ],
            ),
            "params": FieldSchema(
                name="params",
                type=FieldType.OBJECT,
                description="i18n:fields.CodeNode.params",
                required=False,
                expression_mode=ExpressionMode.BOTH,
                category=FieldCategory.PARAMETERS,
                default={},
                example={"period": 14},
                expected_type="dict",
            ),
            "data": FieldSchema(
                name="data",
                type=FieldType.OBJECT,
                description="i18n:fields.CodeNode.data",
                required=False,
                expression_mode=ExpressionMode.EXPRESSION_ONLY,
                category=FieldCategory.PARAMETERS,
                example_binding="{{ nodes.hist.values }}",
                expected_type="any",
            ),
        }
