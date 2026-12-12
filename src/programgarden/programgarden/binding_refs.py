"""Which nodes a node's config reads through ``{{ nodes.<id>... }}`` expressions."""
import ast

from programgarden_core.expression import ExpressionEvaluator

_NOT_BINDINGS = frozenset({"code", "description", "name", "position", "change_notes"})


def _references(source):
    """Node ids named in one expression; ValueError when they cannot be named exactly."""
    try:
        parsed = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"unparsable expression: {source!r}") from exc
    ids, seen = set(), 0
    for item in ast.walk(parsed):
        owner = getattr(item, "value", None)
        if not (isinstance(owner, ast.Name) and owner.id == "nodes"):
            continue
        if isinstance(item, ast.Attribute):
            ids.add(item.attr)
        elif isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant) and isinstance(item.slice.value, str):
            ids.add(item.slice.value)
        else:
            continue
        seen += 1
    uses = sum(isinstance(item, ast.Name) and item.id == "nodes" for item in ast.walk(parsed))
    if uses != seen:
        raise ValueError("a node reference must name its node explicitly")
    return ids


def binding_dependencies(config):
    """Ids of every node ``config`` reads (nested dicts and lists included)."""
    found, queue = set(), [config]
    while queue:
        value = queue.pop()
        if isinstance(value, dict):
            queue.extend(v for k, v in value.items() if k not in _NOT_BINDINGS)
        elif isinstance(value, list):
            queue.extend(value)
        elif isinstance(value, str):
            for match in ExpressionEvaluator.EXPRESSION_PATTERN.finditer(value):
                found |= _references(match.group(1))
    return found
