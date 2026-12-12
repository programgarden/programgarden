
from enum import Enum
from typing import Optional, Any, List, Dict, Union
from pydantic import BaseModel, ConfigDict, Field


class FieldType(str, Enum):

    STRING = "string"
    NUMBER = "number"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    ENUM = "enum"
    ARRAY = "array"
    OBJECT = "object"
    JSON = "json"
    KEY_VALUE_PAIRS = "key_value_pairs"
    CREDENTIAL = "credential"


class FieldCategory(str, Enum):

    PARAMETERS = "parameters"
    SETTINGS = "settings"
    ADVANCED = "advanced"


class ExpressionMode(str, Enum):
    
    FIXED_ONLY = "fixed_only"
    EXPRESSION_ONLY = "expression_only"
    BOTH = "both"


class UIComponent(str, Enum):
    
    TEXT_FORM_FIELD = "text_form_field"
    CHECKBOX = "checkbox"
    DROPDOWN_BUTTON_FORM_FIELD = "dropdown_button_form_field"
    SLIDER = "slider"
    
    CUSTOM_CREDENTIAL_SELECT = "custom_credential_select"
    CUSTOM_SYMBOL_EDITOR = "custom_symbol_editor"
    CUSTOM_EXPRESSION_TOGGLE = "custom_expression_toggle"
    CUSTOM_KEY_VALUE_EDITOR = "custom_key_value_editor"
    CUSTOM_OBJECT_ARRAY_TABLE = "custom_object_array_table"
    CUSTOM_CODE_EDITOR = "custom_code_editor"
    CUSTOM_CREATABLE_SELECT = "custom_creatable_select"
    CUSTOM_DATE_PICKER = "custom_date_picker"
    CUSTOM_TIME_PICKER = "custom_time_picker"
    CUSTOM_DATETIME_PICKER = "custom_datetime_picker"
    CUSTOM_PLUGIN_SELECT = "custom_plugin_select"
    CUSTOM_FIELD_MAPPING_EDITOR = "custom_field_mapping_editor"
    CUSTOM_ORDER_LIST_EDITOR = "custom_order_list_editor"
    CUSTOM_RESILIENCE_EDITOR = "custom_resilience_editor"

    @classmethod
    def get_default_widget_type(cls, field_type: "FieldType") -> str:
        mapping = {
            FieldType.STRING: "text_form_field",
            FieldType.NUMBER: "text_form_field",
            FieldType.INTEGER: "text_form_field",
            FieldType.BOOLEAN: "checkbox",
            FieldType.ENUM: "dropdown_button_form_field",
            FieldType.ARRAY: "text_form_field",
            FieldType.OBJECT: "text_form_field",
            FieldType.KEY_VALUE_PAIRS: "custom_key_value_editor",
            FieldType.CREDENTIAL: "custom_credential_select",
        }
        return mapping.get(field_type, "text_form_field")
    
    @classmethod
    def get_default_for_field_type(cls, field_type: "FieldType") -> "UIComponent":
        mapping = {
            FieldType.STRING: cls.TEXT_FORM_FIELD,
            FieldType.NUMBER: cls.TEXT_FORM_FIELD,
            FieldType.INTEGER: cls.TEXT_FORM_FIELD,
            FieldType.BOOLEAN: cls.CHECKBOX,
            FieldType.ENUM: cls.DROPDOWN_BUTTON_FORM_FIELD,
            FieldType.ARRAY: cls.TEXT_FORM_FIELD,
            FieldType.OBJECT: cls.TEXT_FORM_FIELD,
            FieldType.KEY_VALUE_PAIRS: cls.CUSTOM_KEY_VALUE_EDITOR,
            FieldType.CREDENTIAL: cls.CUSTOM_CREDENTIAL_SELECT,
        }
        return mapping.get(field_type, cls.TEXT_FORM_FIELD)
    
    @classmethod
    def to_widget_type(cls, ui_component: Optional["UIComponent"], field_type: "FieldType") -> str:
        if ui_component is None:
            return cls.get_default_widget_type(field_type)

        return ui_component.value


class FieldSchema(BaseModel):

    name: str = Field(..., description="필드 이름")
    type: FieldType = Field(..., description="필드 데이터 타입")
    display_name: Optional[str] = Field(
        default=None, 
        description="필드 라벨 (UI 표시용). i18n 키 또는 직접 값. 없으면 필드명을 Title Case로 변환"
    )
    description: Optional[str] = Field(default=None, description="필드 설명")
    category: FieldCategory = Field(
        default=FieldCategory.PARAMETERS,
        description="필드 분류 (parameters: 핵심, settings: 부가)"
    )

    required: bool = Field(default=False, description="필수 여부")
    default: Optional[Any] = Field(default=None, description="기본값")

    enum_values: Optional[List[str]] = Field(
        default=None, description="enum 타입의 선택 가능 값 목록"
    )
    enum_labels: Optional[Dict[str, str]] = Field(
        default=None, description="enum 값에 대한 라벨 (예: {'overseas_stock': '해외주식'})"
    )
    min_value: Optional[float] = Field(
        default=None, description="number/integer의 최솟값"
    )
    max_value: Optional[float] = Field(
        default=None, description="number/integer의 최댓값"
    )
    array_item_type: Optional[FieldType] = Field(
        default=None, description="array 타입의 요소 타입"
    )

    expression_mode: ExpressionMode = Field(
        default=ExpressionMode.BOTH,
        description="Fixed/Expression 허용 모드. fixed_only: 고정값만, expression_only: 바인딩 필수, both: 토글 표시"
    )
    
    example: Optional[Any] = Field(
        default=None,
        description="예시 값 (기대하는 데이터 형태)",
    )
    example_binding: Optional[str] = Field(
        default=None,
        description="바인딩 표현식 예시 ({{ nodes.xxx.yyy }})",
    )
    bindable_sources: Optional[List[str]] = Field(
        default=None,
        description="바인딩 가능한 소스 노드와 포트 목록",
    )
    expected_type: Optional[str] = Field(
        default=None,
        description="기대하는 데이터 타입 (검증용, 예: dict[str, float], list[str])",
    )

    ui_component: Optional[UIComponent] = Field(
        default=None,
        description="UI 컴포넌트 타입. None이면 FieldType에 따른 기본 컴포넌트 사용. 모든 컴포넌트는 바인딩 지원.",
    )
    ui_options: Optional[Dict[str, Any]] = Field(
        default=None,
        description="UI 컴포넌트 세부 옵션 (예: code_editor의 language, creatable_select의 file_extension 등)",
    )
    placeholder: Optional[str] = Field(
        default=None, description="입력 필드 placeholder"
    )
    group: Optional[str] = Field(
        default=None, description="필드 그룹 (UI에서 그룹핑용)"
    )

    disabled_when: Optional[str] = Field(
        default=None,
        description="조건부 비활성화 표현식 (예: 'has_incoming_portfolio_edge')",
    )
    read_only_when: Optional[str] = Field(
        default=None,
        description="조건부 읽기전용 표현식 (예: 'is_child_node')",
    )
    override_source: Optional[str] = Field(
        default=None,
        description="값이 다른 곳에서 계산되는 경우 출처 표시 (예: 'parent.allocation * parent.total_capital')",
    )
    ui_hint: Optional[str] = Field(
        default=None,
        description="UI 표시 힌트 (inherited, calculated, locked, warning 등)",
    )

    visible_when: Optional[Dict[str, Any]] = Field(
        default=None,
        description="조건부 표시 조건 (예: {'product': 'overseas_stock'}는 product 필드가 'overseas_stock'일 때만 표시)",
    )
    
    depends_on: Optional[Dict[str, List[str]]] = Field(
        default=None,
        description="다른 필드 값에 따른 조건부 표시 (예: {'chart_type': ['line', 'bar']})",
    )
    
    object_schema: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="테이블 컬럼 정의 (예: [{name: 'key', type: 'STRING'}, {name: 'value', type: 'STRING'}])",
    )
    
    child_of: Optional[str] = Field(
        default=None,
        description="부모 필드명. 지정 시 부모 필드 아래 들여쓰기되어 표시됨 (예: 'data')",
    )
    
    collapsed: bool = Field(
        default=False,
        description="기본적으로 접혀있는 필드 (고급 옵션)",
    )
    help_text: Optional[str] = Field(
        default=None,
        description="추가 도움말 텍스트",
    )
    
    credential_types: Optional[List[str]] = Field(
        default=None,
        description="CREDENTIAL_SELECT에서 표시할 credential 타입 목록 (예: ['broker_ls', 'telegram'])",
    )

    model_config = ConfigDict(use_enum_values=True)

    def get_display_name(self, node_type: str) -> str:
        if self.display_name:
            return self.display_name

        return f"i18n:fieldNames.{node_type}.{self.name}"

    def to_config_dict(self, node_type: str) -> Dict[str, Any]:
        config: Dict[str, Any] = {
            "type": self.type.value if hasattr(self.type, 'value') else str(self.type),
            "display_name": self.get_display_name(node_type),
            "required": self.required,
            "category": self.category.value if hasattr(self.category, 'value') else str(self.category),
            "expression_mode": self.expression_mode.value if hasattr(self.expression_mode, 'value') else str(self.expression_mode),
        }

        if self.description:
            config["description"] = self.description

        if self.default is not None:
            config["default"] = self.default

        if self.enum_values:
            config["enum_values"] = self.enum_values
        if self.enum_labels:
            config["enum_labels"] = self.enum_labels

        if self.min_value is not None:
            config["min_value"] = self.min_value
        if self.max_value is not None:
            config["max_value"] = self.max_value

        if self.array_item_type:
            config["array_item_type"] = self.array_item_type.value if hasattr(self.array_item_type, 'value') else str(self.array_item_type)

        if self.object_schema:
            config["sub_fields"] = self.object_schema

        if self.example is not None:
            config["example"] = self.example
        if self.example_binding:
            config["example_binding"] = self.example_binding
        if self.bindable_sources:
            config["bindable_sources"] = self.bindable_sources
        if self.expected_type:
            config["expected_type"] = self.expected_type

        if self.ui_component:
            config["ui_component"] = self.ui_component.value if hasattr(self.ui_component, 'value') else str(self.ui_component)
        if self.ui_options:
            config["ui_options"] = self.ui_options
        if self.placeholder:
            config["placeholder"] = self.placeholder
        if self.help_text:
            config["help_text"] = self.help_text

        if self.group:
            config["group"] = self.group

        if self.visible_when:
            config["visible_when"] = self.visible_when

        if self.credential_types:
            config["credential_types"] = self.credential_types

        return config


class FieldValueType(str, Enum):

    FIXED = "fixed"
    BINDING = "binding"
    EXPRESSION = "expression"


def parse_field_value(value: Any) -> tuple[FieldValueType, Any, Optional[str]]:
    import re

    if value is None:
        return FieldValueType.FIXED, None, None

    if not isinstance(value, str):
        return FieldValueType.FIXED, value, None

    expression_pattern = re.compile(r'\{\{.*?\}\}')
    if expression_pattern.search(value):
        return FieldValueType.EXPRESSION, value, None

    return FieldValueType.FIXED, value, None


def is_expression(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    import re
    return bool(re.search(r'\{\{.*?\}\}', value))


class FieldsDict(dict):

    def get_field_type(self, key: str) -> FieldValueType:
        value = self.get(key)
        value_type, _, _ = parse_field_value(value)
        return value_type

    def has_expressions(self) -> bool:
        return any(is_expression(v) for v in self.values())

    def get_expression_fields(self) -> List[str]:
        return [k for k, v in self.items() if is_expression(v)]

    def get_fixed_fields(self) -> Dict[str, Any]:
        return {k: v for k, v in self.items() if not is_expression(v)}
