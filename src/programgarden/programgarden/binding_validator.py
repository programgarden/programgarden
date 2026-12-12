
from typing import Any, Optional, Tuple, Callable, Dict
from dataclasses import dataclass


@dataclass
class BindingValidationResult:
    
    field_name: str
    is_valid: bool
    error_message: Optional[str] = None
    actual_type: Optional[str] = None
    expected_type: Optional[str] = None


class BindingTypeValidator:
    
    TYPE_VALIDATORS: Dict[str, Callable[[Any], bool]] = {
        "dict": lambda v: isinstance(v, dict),
        "list": lambda v: isinstance(v, list),
        "float": lambda v: isinstance(v, (int, float)),
        "int": lambda v: isinstance(v, int),
        "str": lambda v: isinstance(v, str),
        "bool": lambda v: isinstance(v, bool),
        "any": lambda v: True,
        
        "dict[str, float]": lambda v: (
            isinstance(v, dict) and 
            all(isinstance(k, str) and isinstance(val, (int, float)) for k, val in v.items())
        ),
        "dict[str, any]": lambda v: (
            isinstance(v, dict) and 
            all(isinstance(k, str) for k in v.keys())
        ),
        "list[str]": lambda v: (
            isinstance(v, list) and 
            all(isinstance(i, str) for i in v)
        ),
        "list[dict]": lambda v: (
            isinstance(v, list) and 
            all(isinstance(i, dict) for i in v)
        ),
        "list[float]": lambda v: (
            isinstance(v, list) and 
            all(isinstance(i, (int, float)) for i in v)
        ),
        
        "symbol_list": lambda v: (
            isinstance(v, list) and 
            all(isinstance(i, (str, dict)) for i in v)
        ),
        "market_data": lambda v: isinstance(v, dict),
        "position_data": lambda v: (
            isinstance(v, list) and
            all(isinstance(i, dict) for i in v)
        ),
        "balance_data": lambda v: isinstance(v, dict),
        "order_list": lambda v: isinstance(v, list),
    }
    
    @classmethod
    def validate(
        cls,
        value: Any,
        expected_type: Optional[str],
        field_name: str,
    ) -> Tuple[bool, Optional[str]]:
        if expected_type is None:
            return True, None
        
        if value is None:
            return True, None
        
        validator = cls.TYPE_VALIDATORS.get(expected_type)
        if validator is None:
            return True, None
        
        if validator(value):
            return True, None
        
        actual_type = type(value).__name__
        
        if isinstance(value, list) and len(value) > 0:
            item_type = type(value[0]).__name__
            actual_type = f"list[{item_type}]"
        elif isinstance(value, dict) and len(value) > 0:
            key_type = type(next(iter(value.keys()))).__name__
            val_type = type(next(iter(value.values()))).__name__
            actual_type = f"dict[{key_type}, {val_type}]"
        
        return False, (
            f"'{field_name}' 타입 불일치: "
            f"예상 {expected_type}, 실제 {actual_type}"
        )
    
    @classmethod
    def validate_config(
        cls,
        config: Dict[str, Any],
        field_schemas: Dict[str, Any],
    ) -> list[BindingValidationResult]:
        results = []
        
        for field_name, schema in field_schemas.items():
            if field_name not in config:
                continue
            
            expected_type = getattr(schema, 'expected_type', None)
            if expected_type is None:
                continue
            
            value = config[field_name]
            is_valid, error_msg = cls.validate(value, expected_type, field_name)
            
            if not is_valid:
                results.append(BindingValidationResult(
                    field_name=field_name,
                    is_valid=False,
                    error_message=error_msg,
                    actual_type=type(value).__name__,
                    expected_type=expected_type,
                ))
        
        return results
