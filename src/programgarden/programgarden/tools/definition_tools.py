
from typing import Optional, List, Dict, Any

_workflows: Dict[str, Dict[str, Any]] = {}


def create_workflow(definition: Dict[str, Any]) -> Dict[str, Any]:
    from programgarden_core import WorkflowDefinition
    from programgarden.resolver import WorkflowResolver

    resolver = WorkflowResolver()
    validation = resolver.validate(definition)

    if not validation.is_valid:
        raise ValueError(f"Validation failed: {validation.errors}")

    workflow = WorkflowDefinition(**definition)
    key = f"{workflow.id}@{workflow.version}"
    _workflows[key] = workflow.model_dump()
    _workflows[workflow.id] = workflow.model_dump()

    return workflow.model_dump()


def validate_workflow(definition: Dict[str, Any]) -> Dict[str, Any]:
    from programgarden.resolver import WorkflowResolver

    resolver = WorkflowResolver()
    result = resolver.validate(definition)

    return {
        "is_valid": result.is_valid,
        "errors": result.errors,
        "warnings": result.warnings,
    }


def get_workflow(
    workflow_id: str,
    version: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if version:
        key = f"{workflow_id}@{version}"
        return _workflows.get(key)
    return _workflows.get(workflow_id)


def list_workflows() -> List[Dict[str, Any]]:
    result = []
    seen = set()

    for key, workflow in _workflows.items():
        if "@" in key:
            continue
        if workflow["id"] not in seen:
            result.append({
                "id": workflow["id"],
                "name": workflow.get("name"),
                "version": workflow.get("version"),
                "description": workflow.get("description"),
            })
            seen.add(workflow["id"])

    return result


def update_workflow(
    workflow_id: str,
    definition: Dict[str, Any],
) -> Dict[str, Any]:
    definition["id"] = workflow_id

    if "version" not in definition:
        old = get_workflow(workflow_id)
        if old:
            parts = old.get("version", "1.0.0").split(".")
            parts[-1] = str(int(parts[-1]) + 1)
            definition["version"] = ".".join(parts)

    return create_workflow(definition)


def delete_workflow(workflow_id: str) -> bool:
    deleted = False

    keys_to_delete = [k for k in _workflows.keys() if k.startswith(workflow_id)]
    for key in keys_to_delete:
        del _workflows[key]
        deleted = True

    return deleted
