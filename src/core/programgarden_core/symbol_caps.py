
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

PRODUCTS: Tuple[str, ...] = ("korea_stock", "overseas_stock", "overseas_futures")

PRODUCT_LABELS_KO: Dict[str, str] = {
    "korea_stock": "국내주식",
    "overseas_stock": "해외주식",
    "overseas_futures": "해외선물",
}

PRICE_NODE_PRODUCTS: Dict[str, Optional[str]] = {
    "OverseasStockRealMarketDataNode": "overseas_stock",
    "OverseasFuturesRealMarketDataNode": "overseas_futures",
    "KoreaStockRealMarketDataNode": "korea_stock",
    "RealMarketDataNode": None,
}

_BROKER_PRODUCTS: Dict[str, str] = {
    "OverseasStockBrokerNode": "overseas_stock",
    "OverseasFuturesBrokerNode": "overseas_futures",
    "KoreaStockBrokerNode": "korea_stock",
}

_DYNAMIC_SOURCE_HINTS: Tuple[str, ...] = (
    "Screener", "MarketUniverse", "SymbolQuery", "SymbolFilter", "Ranking",
    "Account", "ExclusionList", "Code", "AIAgent", "Condition", "Portfolio",
    "SQLite", "HTTP", "Historical", "Fundamental",
    "FuturesContract", "MarketData", "PositionSizing", "Logic", "OrderEvent",
)

_NODE_REF = re.compile(r"nodes\.([A-Za-z0-9_\-]+)")
_PURE_PICK = re.compile(
    r"^\{\{\s*nodes\.([A-Za-z0-9_\-]+)((?:\.[A-Za-z_][A-Za-z0-9_]*)*)\[\s*(\d+)\s*\](?:\.\w+)*\s*\}\}$"
)
_MAX_DEPTH = 6


def normalize_symbol(value: Any) -> Optional[str]:
    if isinstance(value, dict):
        value = value.get("symbol") or value.get("code") or value.get("shcode")
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    if not text or "{{" in text:
        return None
    return text


def normalize_caps(caps: Optional[Mapping[str, Any]]) -> Optional[Dict[str, int]]:
    if caps is None:
        return None
    if not isinstance(caps, Mapping):
        raise ValueError("symbol_caps must be a mapping of product -> int")
    out: Dict[str, int] = {}
    for product, value in caps.items():
        if product not in PRODUCTS:
            raise ValueError(f"unknown product in symbol_caps: {product!r}")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"symbol_caps[{product!r}] must be a non-negative int")
        out[product] = value
    return out


def _nodes_by_id(workflow: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    nodes = workflow.get("nodes") or []
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(nodes, dict):
        nodes = [dict(v, id=v.get("id", k)) for k, v in nodes.items() if isinstance(v, dict)]
    for node in nodes:
        if isinstance(node, dict) and isinstance(node.get("id"), str):
            out[node["id"]] = node
    return out


def _edge_ends(edge: Any) -> Tuple[Optional[str], Optional[str]]:
    if not isinstance(edge, dict):
        return None, None
    src = edge.get("from") or edge.get("from_node") or edge.get("source") or edge.get("from_node_id")
    dst = edge.get("to") or edge.get("to_node") or edge.get("target") or edge.get("to_node_id")
    if isinstance(src, str):
        src = src.split(".", 1)[0]
    if isinstance(dst, str):
        dst = dst.split(".", 1)[0]
    return (src if isinstance(src, str) else None, dst if isinstance(dst, str) else None)


def _predecessors(workflow: Mapping[str, Any]) -> Dict[str, List[str]]:
    preds: Dict[str, List[str]] = {}
    for edge in workflow.get("edges") or []:
        src, dst = _edge_ends(edge)
        if src and dst:
            preds.setdefault(dst, []).append(src)
    return preds


def _refs(value: Any) -> List[str]:
    found: List[str] = []
    if isinstance(value, str):
        found.extend(_NODE_REF.findall(value))
    elif isinstance(value, dict):
        for v in value.values():
            found.extend(_refs(v))
    elif isinstance(value, list):
        for v in value:
            found.extend(_refs(v))
    return found


def _strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _pure_picks(value: Any) -> Optional[List[Tuple[str, str, int]]]:
    picks: List[Tuple[str, str, int]] = []
    for text in _strings(value):
        if "{{" not in text:
            continue
        match = _PURE_PICK.match(text.strip())
        if match is None:
            return None
        picks.append((match.group(1), match.group(2), int(match.group(3))))
    return picks or None


def _is_expression(value: Any) -> bool:
    return isinstance(value, str) and "{{" in value


def _has_expression(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_has_expression(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_expression(v) for v in value)
    return _is_expression(value)


def workflow_broker_product(workflow: Mapping[str, Any]) -> Optional[str]:
    products: Set[str] = set()
    for node in _nodes_by_id(workflow).values():
        ntype = node.get("type")
        if ntype in _BROKER_PRODUCTS:
            products.add(_BROKER_PRODUCTS[ntype])
        elif ntype == "BrokerNode":
            product = node.get("product") or (node.get("config") or {}).get("product")
            if product in PRODUCTS:
                products.add(product)
    return products.pop() if len(products) == 1 else None


def price_node_product(node: Mapping[str, Any], workflow: Mapping[str, Any]) -> Optional[str]:
    ntype = node.get("type")
    if ntype not in PRICE_NODE_PRODUCTS:
        return None
    product = PRICE_NODE_PRODUCTS[ntype]
    return product or workflow_broker_product(workflow)


class _Walker:
    def __init__(self, workflow: Mapping[str, Any]):
        self.nodes = _nodes_by_id(workflow)
        self.preds = _predecessors(workflow)

    def literal_list(self, node_id: str, field: str, depth: int) -> Tuple[List[str], List[str]]:
        node = self.nodes.get(node_id) or {}
        value = node.get(field)
        if value is None and isinstance(node.get("config"), dict):
            value = node["config"].get(field)
        if isinstance(value, list):
            if field == "array":
                value = [v for entry in value for v in (entry if isinstance(entry, list) else [entry])]
            symbols = [s for s in (normalize_symbol(v) for v in value) if s]
            return symbols, []
        if _is_expression(value):
            return self.from_refs(_refs(value), depth + 1)
        if value is None and field == "array":
            return self.from_sources(self.preds.get(node_id, []), depth + 1)
        return [], []

    def source(self, node_id: str, depth: int) -> Tuple[List[str], List[str]]:
        if depth > _MAX_DEPTH:
            return [], []
        node = self.nodes.get(node_id)
        if not node:
            return [], []
        ntype = str(node.get("type") or "")
        if ntype == "SplitNode":
            return self.literal_list(node_id, "array", depth)
        if ntype == "WatchlistNode":
            return self.literal_list(node_id, "symbols", depth)
        if any(hint in ntype for hint in _DYNAMIC_SOURCE_HINTS):
            return [], [ntype]
        return [], []

    def from_refs(self, refs: Iterable[str], depth: int) -> Tuple[List[str], List[str]]:
        return self.from_sources(list(dict.fromkeys(refs)), depth)

    def pick_list(self, node_id: str, port_path: str = "") -> Optional[List[Any]]:
        node = self.nodes.get(node_id) or {}
        ntype = str(node.get("type") or "")
        field = {"SplitNode": "array", "WatchlistNode": "symbols"}.get(ntype)
        allowed_ports = {"SplitNode": (".items",), "WatchlistNode": ("", ".symbols")}.get(ntype, ())
        if field is None or port_path not in allowed_ports:
            return None
        value = node.get(field)
        if value is None and isinstance(node.get("config"), dict):
            value = node["config"].get(field)
        if not isinstance(value, list) or any(_has_expression(entry) for entry in value):
            return None
        if ntype == "WatchlistNode":
            value = [e for e in value if isinstance(e, str) or (isinstance(e, dict) and e.get("symbol"))]
        return value

    def ancestors(self, node_id: str) -> List[Tuple[str, int]]:
        out: List[Tuple[str, int]] = []
        seen = {node_id}
        frontier = [node_id]
        distance = 0
        while frontier:
            distance += 1
            nxt: List[str] = []
            for nid in frontier:
                for parent in self.preds.get(nid, []):
                    if parent not in seen:
                        seen.add(parent)
                        nxt.append(parent)
                        out.append((parent, distance))
            frontier = nxt
        return out

    def upstream(self, node_id: str, depth: int) -> Tuple[List[str], List[str]]:
        symbols, dynamic = self.from_sources(self.preds.get(node_id, []), depth)
        ancestors = self.ancestors(node_id)
        types = {nid: str((self.nodes.get(nid) or {}).get("type") or "") for nid, _ in ancestors}
        for nid, _dist in ancestors:
            if types[nid] == "WatchlistNode":
                s, d = self.literal_list(nid, "symbols", depth)
            elif "Account" in types[nid]:
                s, d = [], [types[nid]]
            else:
                continue
            symbols.extend(x for x in s if x not in symbols)
            dynamic.extend(x for x in d if x not in dynamic)
        return symbols, dynamic

    def from_expression(self, value: Any, depth: int, node_id: Optional[str] = None) -> Tuple[List[str], List[str]]:
        refs = _refs(value)

        def whole() -> Tuple[List[str], List[str]]:
            symbols, dynamic = self.from_refs(refs, depth)
            if node_id is not None:
                up_s, up_d = self.upstream(node_id, depth)
                symbols = symbols + [x for x in up_s if x not in symbols]
                dynamic = dynamic + [x for x in up_d if x not in dynamic]
            return symbols, dynamic

        picks = _pure_picks(value)
        if picks is None:
            return whole()
        symbols: List[str] = []
        for nid, port_path, idx in dict.fromkeys(picks):
            items = self.pick_list(nid, port_path)
            picked = normalize_symbol(items[idx]) if items is not None and idx < len(items) else None
            if picked is None:
                return whole()
            if picked not in symbols:
                symbols.append(picked)
        return symbols, []

    def from_sources(self, node_ids: Iterable[str], depth: int) -> Tuple[List[str], List[str]]:
        symbols: List[str] = []
        dynamic: List[str] = []
        for nid in node_ids:
            s, d = self.source(nid, depth)
            symbols.extend(s)
            dynamic.extend(d)
        return symbols, dynamic

    def price_node(self, node: Mapping[str, Any]) -> Tuple[List[str], List[str]]:
        single = node.get("symbol")
        if single is None and isinstance(node.get("config"), dict):
            single = node["config"].get("symbol")
        if isinstance(single, dict) and single:
            literal = normalize_symbol(single)
            if literal:
                return [literal], []
            if _refs(single):
                return self.from_expression(single, 1, node["id"])
            if not _has_expression(single):
                return [], []
        elif _is_expression(single) and _refs(single):
            return self.from_expression(single, 1, node["id"])
        return self.upstream(node["id"], 1)


def count_static_symbols(workflow: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    walker = _Walker(workflow)
    result: Dict[str, Dict[str, Any]] = {}
    for node in walker.nodes.values():
        product = price_node_product(node, workflow)
        if node.get("type") not in PRICE_NODE_PRODUCTS:
            continue
        product = product or "unknown"
        symbols, dynamic = walker.price_node(node)
        entry = result.setdefault(product, {"static": 0, "symbols": [], "dynamic_sources": []})
        for sym in symbols:
            if sym not in entry["symbols"]:
                entry["symbols"].append(sym)
        for d in dynamic:
            if d not in entry["dynamic_sources"]:
                entry["dynamic_sources"].append(d)
        entry["static"] = len(entry["symbols"])
    return result


def _tier_phrase(tier_label: Optional[str]) -> str:
    return f"지금 설정({tier_label})에서는" if tier_label else "지금 설정에서는"


def trim_notice_message_ko(
    product: str, cap: int, kept: List[str], dropped: List[str], tier_label: Optional[str] = None
) -> str:
    label = PRODUCT_LABELS_KO.get(product, product)
    shown = ", ".join(dropped[:5]) + (f" 외 {len(dropped) - 5}개" if len(dropped) > 5 else "")
    return (
        f"{_tier_phrase(tier_label)} 자동매매 하나당 {label}을 {cap}종목까지 지켜볼 수 있어요. "
        f"가진 종목은 모두 지켜보고, 안 가진 종목은 고른 순서대로 {cap}개만 지켜봐요. 빠진 종목: {shown}"
    )


__all__ = [
    "PRODUCTS",
    "PRODUCT_LABELS_KO",
    "PRICE_NODE_PRODUCTS",
    "normalize_symbol",
    "normalize_caps",
    "workflow_broker_product",
    "price_node_product",
    "count_static_symbols",
    "trim_notice_message_ko",
]
