
import json
from pathlib import Path
from typing import Optional, Dict, Any, List

_current_locale: str = "en"
_translations: Dict[str, Dict[str, str]] = {}
_locales_dir: Path = Path(__file__).parent / "locales"


def _load_locale(locale: str) -> Dict[str, str]:
    if locale in _translations:
        return _translations[locale]
    
    locale_file = _locales_dir / f"{locale}.json"
    if not locale_file.exists():
        return {}
    
    with open(locale_file, "r", encoding="utf-8") as f:
        _translations[locale] = json.load(f)
    
    return _translations[locale]


def set_locale(locale: str) -> None:
    global _current_locale
    _current_locale = locale
    _load_locale(locale)


def get_locale() -> str:
    return _current_locale


def get_available_locales() -> List[str]:
    locales = []
    for f in _locales_dir.glob("*.json"):
        locales.append(f.stem)
    return sorted(locales)


def t(key: str, locale: Optional[str] = None, **kwargs) -> str:
    loc = locale or _current_locale
    translations = _load_locale(loc)
    
    if key in translations:
        text = translations[key]
        if kwargs:
            return text.format(**kwargs)
        return text
    
    if loc != "en":
        en_translations = _load_locale("en")
        if key in en_translations:
            text = en_translations[key]
            if kwargs:
                return text.format(**kwargs)
            return text
    
    return key


def translate_schema(schema: Dict[str, Any], locale: Optional[str] = None) -> Dict[str, Any]:
    loc = locale or _current_locale
    result = schema.copy()
    node_type = result.get("node_type", "")
    
    if "node_type" in result:
        name_key = f"nodes.{result['node_type']}.name"
        result["display_name"] = t(name_key, loc)
    
    if "description" in result and isinstance(result["description"], str):
        key = result["description"]
        if key.startswith("i18n:"):
            result["description"] = t(key[5:], loc)
    
    if "inputs" in result:
        result["inputs"] = [
            _translate_port(port, loc) for port in result["inputs"]
        ]
    
    if "outputs" in result:
        result["outputs"] = [
            _translate_port(port, loc) for port in result["outputs"]
        ]
    
    if "widget_schema" in result and isinstance(result["widget_schema"], dict):
        result["widget_schema"] = _translate_widget_schema(result["widget_schema"], loc, node_type)
    
    if "settings_widget_schema" in result and isinstance(result["settings_widget_schema"], dict):
        result["settings_widget_schema"] = _translate_widget_schema(result["settings_widget_schema"], loc, node_type)

    if "display_data_schema" in result and isinstance(result["display_data_schema"], dict):
        result["display_data_schema"] = _translate_i18n_strings(result["display_data_schema"], loc)

    if "config_schema" in result and isinstance(result["config_schema"], dict):
        result["config_schema"] = _translate_config_schema(result["config_schema"], loc)

    return result


def _translate_i18n_strings(obj: Any, locale: str) -> Any:
    if isinstance(obj, str):
        if obj.startswith("i18n:"):
            return t(obj[5:], locale)
        return obj
    if isinstance(obj, dict):
        return {k: _translate_i18n_strings(v, locale) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_translate_i18n_strings(item, locale) for item in obj]
    return obj


def _translate_port(port: Dict[str, Any], locale: str) -> Dict[str, Any]:
    result = port.copy()
    for field in ("description", "display_name"):
        if field in result and isinstance(result[field], str):
            if result[field].startswith("i18n:"):
                result[field] = t(result[field][5:], locale)
    return result


def _translate_config_schema(config_schema: Dict[str, Any], locale: str) -> Dict[str, Any]:
    result = {}

    for field_name, field_def in config_schema.items():
        if not isinstance(field_def, dict):
            result[field_name] = field_def
            continue

        translated_field = field_def.copy()

        if "display_name" in translated_field and isinstance(translated_field["display_name"], str):
            if translated_field["display_name"].startswith("i18n:"):
                translated_field["display_name"] = t(translated_field["display_name"][5:], locale)

        if "description" in translated_field and isinstance(translated_field["description"], str):
            if translated_field["description"].startswith("i18n:"):
                translated_field["description"] = t(translated_field["description"][5:], locale)

        if "placeholder" in translated_field and isinstance(translated_field["placeholder"], str):
            if translated_field["placeholder"].startswith("i18n:"):
                translated_field["placeholder"] = t(translated_field["placeholder"][5:], locale)

        if "help_text" in translated_field and isinstance(translated_field["help_text"], str):
            if translated_field["help_text"].startswith("i18n:"):
                translated_field["help_text"] = t(translated_field["help_text"][5:], locale)

        if "enum_labels" in translated_field and isinstance(translated_field["enum_labels"], dict):
            translated_labels = {}
            for enum_key, enum_label in translated_field["enum_labels"].items():
                if isinstance(enum_label, str) and enum_label.startswith("i18n:"):
                    translated_labels[enum_key] = t(enum_label[5:], locale)
                else:
                    translated_labels[enum_key] = enum_label
            translated_field["enum_labels"] = translated_labels

        for nested_key in ("object_schema", "sub_fields"):
            if nested_key in translated_field and isinstance(translated_field[nested_key], list):
                translated_field[nested_key] = _translate_i18n_strings(translated_field[nested_key], locale)

        if "ui_options" in translated_field and isinstance(translated_field["ui_options"], dict):
            translated_field["ui_options"] = _translate_i18n_strings(translated_field["ui_options"], locale)

        result[field_name] = translated_field

    return result


def _translate_widget_schema(widget: Dict[str, Any], locale: str, node_type: str = "") -> Dict[str, Any]:
    result = widget.copy()
    
    field_id = (
        widget.get("field_key_of_pydantic") 
        or (widget.get("args", {}).get("fieldKey"))
        or (widget.get("args", {}).get("decoration", {}).get("fieldId"))
    )
    
    if "args" in result and isinstance(result["args"], dict):
        args = result["args"].copy()
        
        if "decoration" in args and isinstance(args["decoration"], dict):
            decoration = args["decoration"].copy()
            
            if "labelText" in decoration:
                label = decoration["labelText"]
                if isinstance(label, str) and label.startswith("i18n:"):
                    decoration["labelText"] = t(label[5:], locale)
                elif field_id and node_type:
                    auto_key = f"fieldNames.{node_type}.{field_id}"
                    translated = t(auto_key, locale)
                    if translated != auto_key:
                        decoration["labelText"] = translated
            
            if "helperText" in decoration:
                helper = decoration["helperText"]
                if isinstance(helper, str):
                    if helper.startswith("i18n:"):
                        decoration["helperText"] = t(helper[5:], locale)
                    elif field_id and node_type:
                        auto_key = f"fields.{node_type}.{field_id}"
                        translated = t(auto_key, locale)
                        if translated != auto_key:
                            decoration["helperText"] = translated
            
            args["decoration"] = decoration
        
        if "text" in args and isinstance(args["text"], str) and args["text"].startswith("i18n:"):
            args["text"] = t(args["text"][5:], locale)

        if "itemLabels" in args and isinstance(args["itemLabels"], dict):
            item_labels = args["itemLabels"].copy()
            for key, label in item_labels.items():
                if isinstance(label, str) and label.startswith("i18n:"):
                    item_labels[key] = t(label[5:], locale)
            args["itemLabels"] = item_labels
        
        if "children" in args and isinstance(args["children"], list):
            args["children"] = [
                _translate_widget_schema(child, locale, node_type) 
                if isinstance(child, dict) else child
                for child in args["children"]
            ]
        
        if "onTrue" in args and isinstance(args["onTrue"], dict):
            args["onTrue"] = _translate_widget_schema(args["onTrue"], locale, node_type)
        if "child" in args and isinstance(args["child"], dict):
            args["child"] = _translate_widget_schema(args["child"], locale, node_type)
        
        if "fixedWidget" in args and isinstance(args["fixedWidget"], dict):
            args["fixedWidget"] = _translate_widget_schema(args["fixedWidget"], locale, node_type)
        if "expressionWidget" in args and isinstance(args["expressionWidget"], dict):
            args["expressionWidget"] = _translate_widget_schema(args["expressionWidget"], locale, node_type)
        
        if "label" in args and isinstance(args["label"], str):
            label = args["label"]
            if label.startswith("i18n:"):
                args["label"] = t(label[5:], locale)
            elif field_id and node_type:
                auto_key = f"fieldNames.{node_type}.{field_id}"
                translated = t(auto_key, locale)
                if translated != auto_key:
                    args["label"] = translated
        
        if "labelText" in args and isinstance(args["labelText"], str):
            label_text = args["labelText"]
            if label_text.startswith("i18n:"):
                args["labelText"] = t(label_text[5:], locale)
            elif field_id and node_type:
                auto_key = f"fieldNames.{node_type}.{field_id}"
                translated = t(auto_key, locale)
                if translated != auto_key:
                    args["labelText"] = translated
        
        if "helperText" in args and isinstance(args["helperText"], str):
            helper = args["helperText"]
            if helper.startswith("i18n:"):
                args["helperText"] = t(helper[5:], locale)
            elif field_id and node_type:
                auto_key = f"fields.{node_type}.{field_id}"
                translated = t(auto_key, locale)
                if translated != auto_key:
                    args["helperText"] = translated
        
        if "fixedHelperText" in args and isinstance(args["fixedHelperText"], str):
            helper = args["fixedHelperText"]
            if helper.startswith("i18n:"):
                args["fixedHelperText"] = t(helper[5:], locale)
            elif field_id and node_type:
                auto_key = f"fields.{node_type}.{field_id}"
                translated = t(auto_key, locale)
                if translated != auto_key:
                    args["fixedHelperText"] = translated
        
        if "expressionHelperText" in args and isinstance(args["expressionHelperText"], str):
            helper = args["expressionHelperText"]
            if helper.startswith("i18n:"):
                args["expressionHelperText"] = t(helper[5:], locale)
        
        result["args"] = args
    
    return result


def translate_category(category: str, locale: Optional[str] = None) -> Dict[str, str]:
    loc = locale or _current_locale
    return {
        "id": category,
        "name": t(f"categories.{category}.name", loc),
        "description": t(f"categories.{category}.description", loc),
    }


class Translator:
    
    def __init__(self, locale: str = "en"):
        self.locale = locale
        _load_locale(locale)
    
    def t(self, key: str, **kwargs) -> str:
        return t(key, self.locale, **kwargs)
    
    def translate_schema(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        return translate_schema(schema, self.locale)
