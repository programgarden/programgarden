
from typing import Optional, List, Dict, Any


def list_node_types(
    category: Optional[str] = None,
    locale: Optional[str] = None,
) -> List[Dict[str, Any]]:
    from programgarden_core import NodeTypeRegistry

    registry = NodeTypeRegistry()
    schemas = registry.list_schemas(category=category, locale=locale)
    return [schema.model_dump() for schema in schemas]


def get_node_schema(node_type: str, locale: Optional[str] = None) -> Optional[Dict[str, Any]]:
    from programgarden_core import NodeTypeRegistry

    registry = NodeTypeRegistry()
    schema = registry.get_schema(node_type, locale=locale)
    if schema:
        return schema.model_dump()

    return None


def list_plugins(
    category: Optional[str] = None,
    product: Optional[str] = None,
) -> List[Dict[str, Any]]:
    from programgarden_core import PluginRegistry
    from programgarden_core.registry.plugin_registry import PluginCategory, ProductType

    registry = PluginRegistry()

    cat = PluginCategory(category) if category else None
    prod = ProductType(product) if product else None

    schemas = registry.list_plugins(category=cat, product=prod)

    return [schema.model_dump() for schema in schemas]


def get_plugin_schema(plugin_id: str, version: Optional[str] = None) -> Optional[Dict[str, Any]]:
    from programgarden_core import PluginRegistry

    registry = PluginRegistry()
    schema = registry.get_schema(plugin_id, version)

    return schema.model_dump() if schema else None


def list_categories(locale: Optional[str] = None) -> List[Dict[str, Any]]:
    from programgarden_core import NodeTypeRegistry

    registry = NodeTypeRegistry()
    return registry.list_categories(locale=locale)
