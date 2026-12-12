
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

_PRESETS_DIR = Path(__file__).parent
_PRESET_CACHE: Dict[str, Dict[str, Any]] = {}


def _load_all() -> Dict[str, Dict[str, Any]]:
    if _PRESET_CACHE:
        return _PRESET_CACHE

    for path in _PRESETS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            preset_id = data.get("id", path.stem)
            _PRESET_CACHE[preset_id] = data
        except (json.JSONDecodeError, OSError):
            continue

    return _PRESET_CACHE


class PresetLoader:

    @staticmethod
    def load_preset(preset_id: str) -> Optional[Dict[str, Any]]:
        if not preset_id or preset_id == "custom":
            return None
        presets = _load_all()
        return presets.get(preset_id)

    @staticmethod
    def apply_preset(preset_id: str, config: Dict[str, Any]) -> Dict[str, Any]:
        preset = PresetLoader.load_preset(preset_id)
        if not preset:
            return config

        result = config.copy()

        preset_prompt = preset.get("system_prompt", "")
        user_prompt = config.get("system_prompt", "")
        if preset_prompt:
            if user_prompt:
                result["system_prompt"] = f"{preset_prompt}\n\n{user_prompt}"
            else:
                result["system_prompt"] = preset_prompt

        if not config.get("output_schema") and preset.get("output_schema"):
            result["output_schema"] = preset["output_schema"]

        default_config = preset.get("default_config", {})
        for key, value in default_config.items():
            if key not in config or config[key] is None:
                result[key] = value

        return result

    @staticmethod
    def list_presets() -> List[Dict[str, str]]:
        presets = _load_all()
        return [
            {
                "id": p["id"],
                "name": p.get("name", p["id"]),
                "name_en": p.get("name_en", p["id"]),
                "description": p.get("description", ""),
                "description_en": p.get("description_en", ""),
                "icon": p.get("icon", ""),
                "suggested_tool_nodes": p.get("suggested_tool_nodes", []),
            }
            for p in presets.values()
        ]

    @staticmethod
    def get_preset_ids() -> List[str]:
        return list(_load_all().keys())

    @staticmethod
    def clear_cache() -> None:
        _PRESET_CACHE.clear()
