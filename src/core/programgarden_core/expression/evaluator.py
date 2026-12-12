
from typing import Any, Callable, Dict, Iterator, Optional, List, Set
import re
import ast
import logging
import operator
import math
import statistics
from datetime import date, datetime, timedelta
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_SINGULAR_ARRAY_ALIASES: Dict[str, str] = {"value": "values", "item": "items"}

PROXY_CHAIN_METHODS: frozenset = frozenset(
    {"all", "first", "last", "filter", "map", "sum", "avg", "flatten"}
)


def _get_nested_value(obj: Any, path: str) -> Any:
    keys = path.split('.')
    current = obj
    for key in keys:
        if current is None:
            return None
        if isinstance(current, dict):
            current = current.get(key)
        elif isinstance(current, NodeOutputProxy) and isinstance(current._data, dict) and key in current._data:
            current = current._data[key]
        else:
            current = getattr(current, key, None)
    return current


def _pluck(lst: List[Any], path: str) -> List[Any]:
    if hasattr(lst, '_get_array'):
        lst = lst._get_array()
    if not isinstance(lst, (list, tuple)):
        return []
    return [_get_nested_value(item, path) for item in lst]


def _flatten(lst: List[Any], nested_key: str) -> List[Any]:
    if hasattr(lst, '_get_array'):
        lst = lst._get_array()
    if not isinstance(lst, (list, tuple)):
        return []
    
    result = []
    for item in lst:
        if not isinstance(item, dict):
            continue
        
        nested_rows = item.get(nested_key, [])
        if not isinstance(nested_rows, (list, tuple)):
            continue
        
        parent_fields = {k: v for k, v in item.items() if k != nested_key}
        
        for row in nested_rows:
            if isinstance(row, dict):
                result.append({**parent_fields, **row})
    
    return result


class DateNamespace:

    FORMAT_PRESETS = {
        'yyyymmdd': '%Y%m%d',
        'iso': '%Y-%m-%d',
    }

    def __init__(self, *, as_of: Optional[str] = None):
        self._as_of = None
        if as_of is not None:
            self._as_of = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
            if self._as_of.tzinfo is None or self._as_of.utcoffset() is None:
                raise ValueError("as_of must include its timezone")

    def _today(self) -> date:
        return self._as_of.date() if self._as_of is not None else date.today()

    def _format_date(self, d: date, fmt: Optional[str] = None) -> str:
        if fmt is None:
            return d.isoformat()
        strftime_fmt = self.FORMAT_PRESETS.get(fmt, fmt)
        return d.strftime(strftime_fmt)

    def today(self, format: Optional[str] = None) -> str:
        return self._format_date(self._today(), format)

    def now(self) -> str:
        return self._as_of.isoformat(timespec="seconds") if self._as_of is not None else datetime.now().isoformat()[:19]

    def ago(self, days: int, format: Optional[str] = None) -> str:
        d = self._today() - timedelta(days=int(days))
        return self._format_date(d, format)

    def later(self, days: int, format: Optional[str] = None) -> str:
        d = self._today() + timedelta(days=int(days))
        return self._format_date(d, format)

    def months_ago(self, months: int, format: Optional[str] = None) -> str:
        d = self._today() - timedelta(days=int(months) * 30)
        return self._format_date(d, format)

    def year_start(self, format: Optional[str] = None) -> str:
        d = date(self._today().year, 1, 1)
        return self._format_date(d, format)

    def year_end(self, format: Optional[str] = None) -> str:
        d = date(self._today().year, 12, 31)
        return self._format_date(d, format)

    def month_start(self, format: Optional[str] = None) -> str:
        d = self._today().replace(day=1)
        return self._format_date(d, format)


class FinanceNamespace:

    def pct_change(self, old: float, new: float) -> float:
        if old == 0:
            return 0.0
        return ((new - old) / old) * 100

    def pct(self, part: float, total: float) -> float:
        if total == 0:
            return 0.0
        return (part / total) * 100

    def discount(self, price: float, pct: float) -> float:
        return price * (1 - pct / 100)

    def markup(self, price: float, pct: float) -> float:
        return price * (1 + pct / 100)

    def annualize(self, ret: float, days: int) -> float:
        if days <= 0:
            return 0.0
        return ((1 + ret / 100) ** (252 / days) - 1) * 100

    def compound(self, principal: float, rate: float, periods: int) -> float:
        return principal * ((1 + rate / 100) ** periods)


class StatsNamespace:

    def mean(self, values: List[float]) -> float:
        if not values:
            return 0.0
        return statistics.mean(values)

    def avg(self, values: List[float]) -> float:
        return self.mean(values)

    def median(self, values: List[float]) -> float:
        if not values:
            return 0.0
        return statistics.median(values)

    def stdev(self, values: List[float]) -> float:
        if len(values) < 2:
            return 0.0
        return statistics.stdev(values)

    def variance(self, values: List[float]) -> float:
        if len(values) < 2:
            return 0.0
        return statistics.variance(values)


class FormatNamespace:

    def pct(self, value: float, decimals: int = 2) -> str:
        return f"{value:.{decimals}f}%"

    def currency(self, value: float, symbol: str = "$", decimals: int = 2) -> str:
        return f"{symbol}{value:,.{decimals}f}"

    def number(self, value: float, decimals: int = 2) -> str:
        return f"{value:,.{decimals}f}"


class ListNamespace:

    def first(self, items: List[Any]) -> Optional[Any]:
        if hasattr(items, '_get_array'):
            items = items._get_array()
        return items[0] if items else None

    def last(self, items: List[Any]) -> Optional[Any]:
        if hasattr(items, '_get_array'):
            items = items._get_array()
        return items[-1] if items else None

    def count(self, items: List[Any]) -> int:
        if hasattr(items, '_get_array'):
            items = items._get_array()
        return len(items) if items else 0

    def pluck(self, items: List[Any], path: str) -> List[Any]:
        return _pluck(items, path)

    def flatten(self, items: List[Any], nested_key: str) -> List[Any]:
        return _flatten(items, nested_key)


class ExpressionError(Exception):

    def __init__(self, message: str, expression: str = "", position: int = -1):
        self.expression = expression
        self.position = position
        super().__init__(f"{message}: {expression}" if expression else message)


class ExpressionMembershipError(ExpressionError):

    code = "EXPRESSION_MEMBERSHIP_ROW_TYPE"


_MEMBERSHIP_FIELDS_SHOWN = 8


def _membership_mismatch(item: Any, rows: List[Any], container: str = "<list>", op: str = "in") -> Optional[str]:
    if not rows:
        return None
    records = sum(1 for row in rows if isinstance(row, dict))
    if records == len(rows) and not isinstance(item, dict):
        fields = sorted({str(key) for row in rows[:20] for key in row})
        field = "symbol" if "symbol" in fields else (fields[0] if fields else "<field>")
        shown = ", ".join(fields[:_MEMBERSHIP_FIELDS_SHOWN]) + (", ..." if len(fields) > _MEMBERSHIP_FIELDS_SHOWN else "")
        kind = type(item).__name__
        count = (f", or count matches: `{container}.filter('{field} == {item}').count() > 0`"
                 if isinstance(item, (str, int, float)) and not isinstance(item, bool) else "")
        return (
            f"`{item!r} {op} {container}` tests a {kind} against record rows (fields: {shown}). A {kind} is never "
            f"equal to a record, so this test could only be {'True' if op == 'not in' else 'False'}. Compare against "
            f"one field instead: `{item!r} {op} {container}.map('{field}').all()`{count}."
        )
    if records == 0 and isinstance(item, dict):
        return (
            f"`<record> {op} {container}` tests a record against plain values ({type(rows[0]).__name__}); a record is "
            f"never equal to one, so this test could only be {'True' if op == 'not in' else 'False'}. Compare one "
            f"field of the record instead: `<record>.<field> {op} {container}`."
        )
    return None


class NodeOutputProxy:

    def __init__(self, data: Any):
        self._data = data

    def _get_array(self) -> List[Any]:
        if isinstance(self._data, list):
            return self._data
        elif isinstance(self._data, dict):
            for key in ["positions", "symbols", "values", "data", "items", "array", "results"]:
                if key in self._data and isinstance(self._data[key], list):
                    return self._data[key]
            for singular, plural in _SINGULAR_ARRAY_ALIASES.items():
                if singular in self._data and plural not in self._data:
                    logger.debug(
                        "ArrayQuery auto-unwrap: dict has '%s' (singular) but no "
                        "'%s' (array) — did you mean '%s'? Wrapping the single "
                        "value as a 1-element list.",
                        singular, plural, plural,
                    )
                    break
            return [self._data]
        return []


    def all(self) -> List[Any]:
        return self._get_array()

    def first(self) -> Optional[Any]:
        arr = self._get_array()
        return arr[0] if arr else None

    def last(self) -> Optional[Any]:
        arr = self._get_array()
        return arr[-1] if arr else None

    def count(self) -> int:
        return len(self._get_array())


    def filter(self, condition: str) -> "NodeOutputProxy":
        arr = self._get_array()
        filtered = _filter_data(arr, condition)
        return NodeOutputProxy(filtered)

    def map(self, field: str) -> "NodeOutputProxy":
        arr = self._get_array()
        mapped = [_get_nested_value(item, field) for item in arr if isinstance(item, dict)]
        return NodeOutputProxy(mapped)

    def sum(self, field: str) -> float:
        arr = self._get_array()
        return sum(
            _get_nested_value(item, field) or 0
            for item in arr
            if isinstance(item, dict)
        )

    def avg(self, field: str) -> float:
        arr = self._get_array()
        values = [
            _get_nested_value(item, field)
            for item in arr
            if isinstance(item, dict) and _get_nested_value(item, field) is not None
        ]
        return sum(values) / len(values) if values else 0

    def flatten(self, nested_key: str) -> "NodeOutputProxy":
        arr = self._get_array()
        flattened = _flatten(arr, nested_key)
        return NodeOutputProxy(flattened)


    def __getattr__(self, name: str) -> Any:
        if isinstance(self._data, dict):
            if name in self._data:
                value = self._data[name]
                if isinstance(value, list):
                    return NodeOutputProxy(value)
                return value
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

    def __getitem__(self, key: Any) -> Any:
        arr = self._get_array()
        if isinstance(key, int):
            return arr[key] if 0 <= key < len(arr) else None
        elif isinstance(self._data, dict):
            return self._data.get(key)
        return None


    def __iter__(self) -> Iterator[Any]:
        return iter(self._get_array())

    def __len__(self) -> int:
        return len(self._get_array())

    def __bool__(self) -> bool:
        return True

    def __contains__(self, item: Any) -> bool:
        rows = self._get_array()
        mismatch = _membership_mismatch(item, rows)
        if mismatch is not None:
            raise ExpressionMembershipError(mismatch)
        return item in rows

    def __repr__(self) -> str:
        return f"NodeOutputProxy({self._data!r})"


def _unwrap_proxies(value: Any) -> Any:
    if isinstance(value, NodeOutputProxy):
        return _unwrap_proxies(value._get_array())
    if isinstance(value, dict):
        plain = {key: _unwrap_proxies(item) for key, item in value.items()}
        return plain if any(plain[key] is not value[key] for key in value) else value
    if isinstance(value, (list, tuple)) and not hasattr(value, "_fields"):
        plain = [_unwrap_proxies(item) for item in value]
        if all(new is old for new, old in zip(plain, value)):
            return value
        return plain if isinstance(value, list) else tuple(plain)
    return value


class NodesProxy:

    def __init__(self, node_outputs: Dict[str, Dict[str, Any]]):
        self._outputs = node_outputs

    def __getattr__(self, node_id: str) -> NodeOutputProxy:
        if node_id in self._outputs:
            return NodeOutputProxy(self._outputs[node_id])
        raise AttributeError(f"Node '{node_id}' not found in outputs")

    def __getitem__(self, node_id: str) -> NodeOutputProxy:
        if node_id in self._outputs:
            return NodeOutputProxy(self._outputs[node_id])
        raise KeyError(f"Node '{node_id}' not found in outputs")

    def __repr__(self) -> str:
        return f"NodesProxy({list(self._outputs.keys())})"


def _filter_data(data: List[Any], condition: str) -> List[Any]:
    import re
    match = re.match(r"(\w+(?:\.\w+)*)\s*(>=|<=|!=|==|>|<)\s*(.+)", condition.strip())
    if not match:
        return data

    field_path, op, value_str = match.groups()
    value = _parse_value(value_str.strip())

    ops = {
        '>': lambda a, b: a is not None and a > b,
        '<': lambda a, b: a is not None and a < b,
        '>=': lambda a, b: a is not None and a >= b,
        '<=': lambda a, b: a is not None and a <= b,
        '==': lambda a, b: a == b,
        '!=': lambda a, b: a != b,
    }

    op_func = ops.get(op)
    if not op_func:
        return data

    return [
        item for item in data
        if isinstance(item, dict) and op_func(_get_nested_value(item, field_path), value)
    ]


def _parse_value(value_str: str) -> Any:
    if (value_str.startswith("'") and value_str.endswith("'")) or \
       (value_str.startswith('"') and value_str.endswith('"')):
        return value_str[1:-1]
    if value_str.lower() == 'true':
        return True
    if value_str.lower() == 'false':
        return False
    if value_str.lower() == 'none':
        return None
    try:
        return int(value_str)
    except ValueError:
        try:
            return float(value_str)
        except ValueError:
            return value_str


@dataclass
class ExpressionContext:

    node_outputs: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    item: Optional[Any] = None
    index: int = 0
    total: int = 0

    current_symbol: Optional[str] = None
    current_index: int = 0

    variables: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        result = {}

        result["nodes"] = NodesProxy(self.node_outputs)

        if self.item is not None:
            result["item"] = self.item
        result["index"] = self.index
        result["total"] = self.total

        if self.current_symbol:
            result["current_symbol"] = self.current_symbol
        result["current_index"] = self.current_index

        result.update(self.variables)

        return result

    def set_iteration_context(self, item: Any, index: int, total: int) -> None:
        self.item = item
        self.index = index
        self.total = total

    def set_node_output(self, node_id: str, port: str, value: Any) -> None:
        if node_id not in self.node_outputs:
            self.node_outputs[node_id] = {}
        self.node_outputs[node_id][port] = value

    def get_node_output(self, node_id: str, port: Optional[str] = None) -> Any:
        if node_id not in self.node_outputs:
            return None

        outputs = self.node_outputs[node_id]
        if port:
            return outputs.get(port)

        if len(outputs) == 1:
            return list(outputs.values())[0]
        return outputs


class SafeEvaluator:

    MAX_AST_DEPTH = 20
    MAX_POWER = 1000
    MAX_RANGE_SIZE = 100_000

    BINARY_OPS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.LShift: operator.lshift,
        ast.RShift: operator.rshift,
        ast.BitOr: operator.or_,
        ast.BitXor: operator.xor,
        ast.BitAnd: operator.and_,
    }

    UNARY_OPS = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
        ast.Not: operator.not_,
        ast.Invert: operator.invert,
    }

    COMPARE_OPS = {
        ast.Eq: operator.eq,
        ast.NotEq: operator.ne,
        ast.Lt: operator.lt,
        ast.LtE: operator.le,
        ast.Gt: operator.gt,
        ast.GtE: operator.ge,
        ast.Is: operator.is_,
        ast.IsNot: operator.is_not,
        ast.In: lambda a, b: a in b,
        ast.NotIn: lambda a, b: a not in b,
    }

    ALLOWED_BUILTINS = {
        "bool": bool,
        "int": int,
        "float": float,
        "str": str,
        "list": list,
        "dict": dict,
        "tuple": tuple,

        "abs": abs,
        "min": min,
        "max": max,
        "sum": sum,
        "pow": pow,
        "round": round,
        "len": len,
        "range": range,
        "sorted": sorted,
        "zip": zip,
        "all": all,
        "any": any,

        "sqrt": math.sqrt,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "ceil": math.ceil,
        "floor": math.floor,
        "pi": math.pi,
        "e": math.e,

        "date": DateNamespace(),
        "finance": FinanceNamespace(),
        "stats": StatsNamespace(),
        "format": FormatNamespace(),
        "lst": ListNamespace(),

        "True": True,
        "False": False,
        "None": None,
        "null": None,
        "true": True,
        "false": False,
    }

    def __init__(self, context: Dict[str, Any]):
        self.context = {**self.ALLOWED_BUILTINS, **context}
        self.context["range"] = self._safe_range
        self._depth = 0

    @staticmethod
    def _safe_range(*args) -> range:
        r = range(*args)
        if len(r) > SafeEvaluator.MAX_RANGE_SIZE:
            raise ExpressionError(
                f"range 크기 {len(r):,}이 최대 허용값 {SafeEvaluator.MAX_RANGE_SIZE:,}을 초과합니다"
            )
        return r

    def evaluate(self, expression: str) -> Any:
        try:
            tree = ast.parse(expression, mode="eval")
            self._depth = 0
            return self._eval_node(tree.body)
        except SyntaxError as e:
            raise ExpressionError(f"구문 오류: {e.msg}", expression, e.offset or -1)
        except ExpressionError:
            raise
        except Exception as e:
            raise ExpressionError(str(e), expression)

    def _eval_node(self, node: ast.AST) -> Any:
        self._depth += 1
        if self._depth > self.MAX_AST_DEPTH:
            raise ExpressionError(
                f"표현식 깊이가 최대 허용값 {self.MAX_AST_DEPTH}을 초과합니다"
            )
        try:
            return self._eval_node_inner(node)
        finally:
            self._depth -= 1

    def _eval_node_inner(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value

        if isinstance(node, ast.Name):
            if node.id not in self.context:
                raise ExpressionError(f"정의되지 않은 변수: {node.id}")
            return self.context[node.id]

        if isinstance(node, ast.BinOp):
            op = self.BINARY_OPS.get(type(node.op))
            if op is None:
                raise ExpressionError(f"지원하지 않는 연산자: {type(node.op).__name__}")
            left = self._eval_node(node.left)
            right = self._eval_node(node.right)
            if isinstance(node.op, ast.Pow):
                if isinstance(right, (int, float)) and abs(right) > self.MAX_POWER:
                    raise ExpressionError(
                        f"지수 {right}이 최대 허용값 {self.MAX_POWER}을 초과합니다"
                    )
            return op(left, right)

        if isinstance(node, ast.UnaryOp):
            op = self.UNARY_OPS.get(type(node.op))
            if op is None:
                raise ExpressionError(f"지원하지 않는 연산자: {type(node.op).__name__}")
            return op(self._eval_node(node.operand))

        if isinstance(node, ast.Compare):
            left = self._eval_node(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                op_func = self.COMPARE_OPS.get(type(op))
                if op_func is None:
                    raise ExpressionError(f"지원하지 않는 비교 연산자: {type(op).__name__}")
                right = self._eval_node(comparator)
                try:
                    holds = op_func(left, right)
                except ExpressionMembershipError:
                    if not isinstance(right, NodeOutputProxy):
                        raise
                    try:
                        label = ast.unparse(comparator)
                    except Exception:
                        label = "<list>"
                    word = "not in" if isinstance(op, ast.NotIn) else "in"
                    raise ExpressionMembershipError(
                        _membership_mismatch(left, right._get_array(), label, word)
                        or "membership test on a list whose rows can never equal the item"
                    ) from None
                if not holds:
                    return False
                left = right
            return True

        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(self._eval_node(v) for v in node.values)
            elif isinstance(node.op, ast.Or):
                return any(self._eval_node(v) for v in node.values)

        if isinstance(node, ast.IfExp):
            if self._eval_node(node.test):
                return self._eval_node(node.body)
            return self._eval_node(node.orelse)

        if isinstance(node, ast.Attribute):
            obj = self._eval_node(node.value)
            if isinstance(obj, dict):
                return obj.get(node.attr)
            if isinstance(obj, NodeOutputProxy) and isinstance(obj._data, dict) and node.attr in obj._data:
                value = obj._data[node.attr]
                return NodeOutputProxy(value) if isinstance(value, list) else value
            return getattr(obj, node.attr, None)

        if isinstance(node, ast.Subscript):
            obj = self._eval_node(node.value)
            key = self._eval_node(node.slice)
            return obj[key]

        if isinstance(node, ast.Call):
            func = self._eval_node(node.func)
            if not callable(func) and isinstance(node.func, ast.Attribute):
                owner = self._eval_node(node.func.value)
                helper = getattr(owner, node.func.attr, None) if isinstance(owner, NodeOutputProxy) else None
                if (
                    helper is None
                    and isinstance(owner, (list, tuple))
                    and node.func.attr in PROXY_CHAIN_METHODS
                    and not hasattr(owner, node.func.attr)
                ):
                    helper = getattr(
                        NodeOutputProxy(owner if isinstance(owner, list) else list(owner)),
                        node.func.attr,
                    )
                if callable(helper):
                    func = helper
            if not callable(func):
                raise ExpressionError(f"호출 불가능한 객체: {func}")
            args = [self._eval_node(arg) for arg in node.args]
            kwargs = {kw.arg: self._eval_node(kw.value) for kw in node.keywords}
            return func(*args, **kwargs)

        if isinstance(node, ast.List):
            return [self._eval_node(elt) for elt in node.elts]

        if isinstance(node, ast.Dict):
            return {
                self._eval_node(k): self._eval_node(v)
                for k, v in zip(node.keys, node.values)
            }

        if isinstance(node, ast.Tuple):
            return tuple(self._eval_node(elt) for elt in node.elts)

        raise ExpressionError(f"지원하지 않는 표현식 타입: {type(node).__name__}")


class ExpressionEvaluator:

    EXPRESSION_PATTERN = re.compile(r'\{\{\s*(.+?)\s*\}\}')

    def __init__(self, context: ExpressionContext):
        self.context = context
        self._context_dict = context.to_dict()

    def is_expression(self, value: Any) -> bool:
        if not isinstance(value, str):
            return False
        return bool(self.EXPRESSION_PATTERN.search(value))

    def evaluate(self, value: Any) -> Any:
        if not self.is_expression(value):
            return value

        full_match = re.fullmatch(r'\{\{\s*(.+?)\s*\}\}', value.strip())
        if full_match:
            expr = full_match.group(1)
            result = self._eval_expression(expr)
            return _unwrap_proxies(result)

        def replace_expr(match: re.Match) -> str:
            expr = match.group(1)
            result = self._eval_expression(expr)
            return str(_unwrap_proxies(result))

        return self.EXPRESSION_PATTERN.sub(replace_expr, value)

    def evaluate_fields(
        self,
        fields: Dict[str, Any],
        on_error: Optional[Callable[[str, Exception], None]] = None,
    ) -> Dict[str, Any]:
        result = {}
        for key, value in fields.items():
            result[key] = self._evaluate_field_value(value, on_error)
        return result

    def _evaluate_field_value(
        self,
        value: Any,
        on_error: Optional[Callable[[str, Exception], None]],
    ) -> Any:
        if isinstance(value, dict):
            return self.evaluate_fields(value, on_error)
        if isinstance(value, list):
            return [self._evaluate_leaf(item, on_error) for item in value]
        return self._evaluate_leaf(value, on_error)

    def _evaluate_leaf(
        self,
        value: Any,
        on_error: Optional[Callable[[str, Exception], None]],
    ) -> Any:
        if on_error is None or not self.is_expression(value):
            return self.evaluate(value)
        try:
            return self.evaluate(value)
        except Exception as exc:
            on_error(value, exc)
            return value

    def _eval_expression(self, expression: str) -> Any:
        evaluator = SafeEvaluator(self._context_dict)
        return evaluator.evaluate(expression)

    def update_context(self, node_id: str, port: str, value: Any) -> None:
        self.context.set_node_output(node_id, port, value)
        self._context_dict = self.context.to_dict()
