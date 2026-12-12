
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

NOT_AUTHORED = object()
LEGACY = object()

NEVER_EVALUATED_KEYS: Dict[str, frozenset] = {
    "CodeNode": frozenset({"code"}),
}


def authored_snapshot(node_type: str, config: Optional[Dict[str, Any]], fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    snapshot = copy.deepcopy(dict(config or {}))
    if fields and "fields" not in snapshot:
        snapshot["fields"] = copy.deepcopy(fields)
    for key in NEVER_EVALUATED_KEYS.get(node_type, ()):
        snapshot.pop(key, None)
    return snapshot


def authored_root(context: Any, node_id: Optional[str]) -> Any:
    if node_id is None:
        return LEGACY
    getter = getattr(context, "authored_node_config", None)
    if not callable(getter):
        return LEGACY
    try:
        snapshot = getter(node_id)
    except Exception:
        return LEGACY
    return snapshot if isinstance(snapshot, dict) else LEGACY


def child(authored: Any, key: Any) -> Any:
    if authored is LEGACY:
        return LEGACY
    if isinstance(authored, dict):
        return authored.get(key, NOT_AUTHORED)
    return NOT_AUTHORED


def element(authored: Any, index: int, length: int) -> Any:
    if authored is LEGACY:
        return LEGACY
    if isinstance(authored, list) and len(authored) == length:
        return authored[index]
    return NOT_AUTHORED


def authored_at(context: Any, node_id: Optional[str], *path: Any) -> Any:
    authored = authored_root(context, node_id)
    for key in path:
        authored = child(authored, key)
    return authored


def may_evaluate(value: Any, authored: Any) -> bool:
    if not isinstance(value, str):
        return False
    if authored is LEGACY:
        return True
    return isinstance(authored, str) and value == authored


def copy_containers(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: copy_containers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [copy_containers(v) for v in value]
    return value


class _Literal:

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value


def shield(value: Any, authored: Any) -> Any:
    if authored is LEGACY:
        return value
    if isinstance(value, str):
        if "{{" in value and not may_evaluate(value, authored):
            return _Literal(value)
        return value
    if isinstance(value, dict):
        if isinstance(authored, dict):
            return {k: shield(v, authored.get(k, NOT_AUTHORED)) for k, v in value.items()}
        return _Literal(value)
    if isinstance(value, list):
        if isinstance(authored, list) and len(authored) == len(value):
            return [shield(v, a) for v, a in zip(value, authored)]
        return _Literal(value)
    return value


def _rebuild_like_evaluate_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _rebuild_like_evaluate_fields(v) for k, v in value.items()}
    if isinstance(value, list):
        return list(value)
    return value


def unshield(value: Any, authored: Any) -> Any:
    if isinstance(value, _Literal):
        return _rebuild_like_evaluate_fields(value.value)
    if authored is LEGACY:
        return value
    if isinstance(value, dict) and isinstance(authored, dict):
        return {k: unshield(v, authored.get(k, NOT_AUTHORED)) for k, v in value.items()}
    if isinstance(value, list) and isinstance(authored, list) and len(value) == len(authored):
        return [unshield(v, a) for v, a in zip(value, authored)]
    return value


def shield_config(config: Dict[str, Any], authored: Any) -> Dict[str, Any]:
    return {k: shield(v, child(authored, k)) for k, v in config.items()}


def unshield_config(config: Dict[str, Any], authored: Any) -> Dict[str, Any]:
    return {k: unshield(v, child(authored, k)) for k, v in config.items()}


def evaluate_fields_authored(evaluator: Any, fields: Dict[str, Any], authored: Any, on_error: Any = None) -> Dict[str, Any]:
    shielded = shield_config(fields, authored)
    if on_error is None:
        resolved = evaluator.evaluate_fields(shielded)
    else:
        resolved = evaluator.evaluate_fields(shielded, on_error=on_error)
    return unshield_config(resolved, authored)
