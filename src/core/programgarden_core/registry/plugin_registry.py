
from typing import Optional, List, Dict, Any, Callable, TYPE_CHECKING
from pydantic import BaseModel, ConfigDict, Field
from enum import Enum

if TYPE_CHECKING:
    from programgarden_core.models.plugin_resource import PluginResourceHints, TrustLevel


class PluginCategory(str, Enum):

    TECHNICAL = "technical"
    POSITION = "position"


class ProductType(str, Enum):

    OVERSEAS_STOCK = "overseas_stock"
    OVERSEAS_FUTURES = "overseas_futures"
    KOREA_STOCK = "korea_stock"


class PluginSchema(BaseModel):

    id: str = Field(..., description="플러그인 ID")
    name: Optional[str] = Field(default=None, description="플러그인 이름")
    category: PluginCategory = Field(..., description="플러그인 카테고리")
    version: str = Field(default="1.0.0", description="플러그인 버전")
    description: Optional[str] = Field(default=None, description="플러그인 설명")

    products: List[ProductType] = Field(
        default_factory=lambda: [ProductType.OVERSEAS_STOCK, ProductType.OVERSEAS_FUTURES],
        description="지원 상품 유형",
    )

    fields_schema: Dict[str, Any] = Field(
        default_factory=dict,
        description="필드 스키마 (타입, 기본값, 바인딩 가능 여부 등)",
    )

    required_data: List[str] = Field(
        default_factory=list,
        description="필요한 데이터 (price_data, volume_data, position_data 등)",
    )

    required_fields: List[str] = Field(
        default_factory=lambda: ["symbol", "exchange", "date", "close"],
        description="extract에 필수로 포함해야 하는 필드 (symbol, exchange, date, close 등)",
    )
    optional_fields: List[str] = Field(
        default_factory=list,
        description="extract에 선택적으로 포함할 수 있는 필드 (open, high, low, volume 등)",
    )

    author: Optional[str] = Field(default=None, description="작성자")
    tags: List[str] = Field(default_factory=list, description="태그")
    
    locales: Dict[str, Dict[str, str]] = Field(
        default_factory=dict,
        description="다국어 번역 (locale: {name, description, fields.xxx})",
    )
    
    output_fields: Dict[str, Dict[str, str]] = Field(
        default_factory=dict,
        description="symbol_results 내 플러그인 고유 출력 필드 메타데이터 ({field: {type, description}})",
    )

    resource_hints: Optional[Dict[str, Any]] = Field(
        default=None,
        description="플러그인 리소스 사용 힌트 (PluginResourceHints)",
    )
    trust_level: str = Field(
        default="community",
        description="플러그인 신뢰 레벨 (core, verified, community)",
    )
    symbols_independent: bool = Field(
        default=False,
        description="True only when each symbol's result depends on its own rows alone (no ranking, cross-sectional "
                    "or portfolio math, no shared state); only then may a large ConditionNode call be split into batches",
    )
    
    def get_localized_name(self, locale: str = "en") -> str:
        if locale in self.locales and "name" in self.locales[locale]:
            return self.locales[locale]["name"]
        return self.name or self.id
    
    def get_localized_description(self, locale: str = "en") -> str:
        if locale in self.locales and "description" in self.locales[locale]:
            return self.locales[locale]["description"]
        return self.description or ""
    
    def get_output_field_description(self, field_name: str) -> str:
        if field_name in self.output_fields:
            return self.output_fields[field_name].get("description", "")
        return ""

    def get_localized_field_description(self, field_name: str, locale: str = "en") -> str:
        key = f"fields.{field_name}"
        if locale in self.locales and key in self.locales[locale]:
            return self.locales[locale][key]
        if field_name in self.fields_schema:
            return self.fields_schema[field_name].get("description", "")
        return ""
    
    def to_localized_dict(self, locale: str = "en") -> Dict[str, Any]:
        result = self.model_dump()
        result["display_name"] = self.get_localized_name(locale)
        result["display_description"] = self.get_localized_description(locale)
        
        if self.fields_schema:
            for field_name in self.fields_schema:
                if "description" in result["fields_schema"][field_name]:
                    localized_desc = self.get_localized_field_description(field_name, locale)
                    if localized_desc:
                        result["fields_schema"][field_name]["description"] = localized_desc
        
        return result

    model_config = ConfigDict(use_enum_values=True)


class PluginRegistry:

    _instance: Optional["PluginRegistry"] = None
    _plugins: Dict[str, Dict[str, Any]] = {}
    _schemas: Dict[str, PluginSchema] = {}

    def __new__(cls) -> "PluginRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._plugins = {}
            cls._instance._schemas = {}
        return cls._instance

    def register(
        self,
        plugin_id: str,
        plugin_callable: Callable,
        schema: PluginSchema,
    ) -> None:
        version = schema.version

        if plugin_id not in self._plugins:
            self._plugins[plugin_id] = {}

        self._plugins[plugin_id][version] = plugin_callable
        self._schemas[f"{plugin_id}@{version}"] = schema

        self._schemas[plugin_id] = schema

    def register_dynamic(
        self,
        plugin_id: str,
        plugin_callable: Callable,
        schema: PluginSchema,
    ) -> None:
        if not callable(plugin_callable):
            raise TypeError(
                f"plugin_callable must be callable, got {type(plugin_callable).__name__}. "
                f"Plugin '{plugin_id}' registration failed."
            )

        if plugin_id in self._plugins:
            existing = self._schemas.get(plugin_id)
            existing_info = ""
            if existing:
                author = existing.author or "unknown"
                version = existing.version
                existing_info = f" (version={version}, author={author})"
            raise ValueError(
                f"Plugin '{plugin_id}' is already registered{existing_info}. "
                f"Choose a different plugin_id to avoid overwriting the existing plugin."
            )

        self.register(plugin_id, plugin_callable, schema)

    def get(
        self,
        plugin_id: str,
        version: Optional[str] = None,
    ) -> Optional[Callable]:
        if "@" in plugin_id:
            plugin_id, version = plugin_id.split("@", 1)

        if plugin_id not in self._plugins:
            return None

        versions = self._plugins[plugin_id]

        if version:
            return versions.get(version)

        if versions:
            latest = sorted(versions.keys(), reverse=True)[0]
            return versions[latest]

        return None

    def get_schema(
        self,
        plugin_id: str,
        version: Optional[str] = None,
        locale: Optional[str] = None,
    ) -> Optional[PluginSchema]:
        if version:
            schema = self._schemas.get(f"{plugin_id}@{version}")
        else:
            schema = self._schemas.get(plugin_id)
        return schema

    def get_schema_localized(
        self,
        plugin_id: str,
        locale: str = "en",
        version: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        schema = self.get_schema(plugin_id, version)
        if schema:
            return schema.to_localized_dict(locale)
        return None

    def list_plugins(
        self,
        category: Optional[PluginCategory] = None,
        product: Optional[ProductType] = None,
        locale: Optional[str] = None,
    ) -> List[Any]:
        result = []
        seen = set()

        for key, schema in self._schemas.items():
            if "@" in key:
                continue

            if category and schema.category != category:
                continue

            if product and product not in schema.products:
                continue

            if schema.id not in seen:
                if locale:
                    result.append(schema.to_localized_dict(locale))
                else:
                    result.append(schema)
                seen.add(schema.id)

        return result

    def list_by_category(self) -> Dict[str, List[PluginSchema]]:
        result: Dict[str, List[PluginSchema]] = {}

        for category in PluginCategory:
            plugins = self.list_plugins(category=category)
            if plugins:
                result[category.value] = plugins

        return result

    def search(
        self,
        query: str,
        category: Optional[PluginCategory] = None,
    ) -> List[PluginSchema]:
        query_lower = query.lower()
        result = []

        for schema in self.list_plugins(category=category):
            searchable = " ".join([
                schema.id.lower(),
                (schema.name or "").lower(),
                (schema.description or "").lower(),
                " ".join(schema.tags).lower(),
            ])

            if query_lower in searchable:
                result.append(schema)

        return result
