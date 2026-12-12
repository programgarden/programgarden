
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from programgarden_core.symbol_caps import PRODUCTS, normalize_caps, normalize_symbol

MARKET_DATA_MODES = ("poll", "stream")

DEFAULT_POLL_INTERVAL_S: Mapping[str, float] = MappingProxyType({
    "overseas_stock": 1.0,
    "overseas_futures": 1.0,
    "korea_stock": 3.0,
})

MIN_POLL_INTERVAL_S: Mapping[str, float] = MappingProxyType({
    "overseas_stock": 1.0,
    "overseas_futures": 1.0,
    "korea_stock": 3.0,
})


def checked_poll_interval(product: str, value: Any) -> float:
    if product not in MIN_POLL_INTERVAL_S:
        raise ValueError(f"unknown product: {product!r}")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"poll interval for {product!r} must be a number")
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"poll interval for {product!r} must be a finite positive number")
    return max(seconds, MIN_POLL_INTERVAL_S[product])


@dataclass(frozen=True)
class RuntimeLimits:

    symbol_caps: Optional[Mapping[str, int]] = None
    market_data_mode: str = "poll"
    poll_interval_s: Optional[Mapping[str, float]] = None
    tier_label: Optional[str] = None
    host_managed: bool = False

    def __post_init__(self) -> None:
        caps = normalize_caps(self.symbol_caps)
        object.__setattr__(self, "symbol_caps", MappingProxyType(caps) if caps is not None else None)
        if self.market_data_mode not in MARKET_DATA_MODES:
            raise ValueError(f"market_data_mode must be one of {MARKET_DATA_MODES}")
        intervals = None
        if self.poll_interval_s is not None:
            if not isinstance(self.poll_interval_s, Mapping):
                raise ValueError("poll_interval_s must be a mapping of product -> seconds")
            intervals = {}
            for product, value in self.poll_interval_s.items():
                if product not in PRODUCTS:
                    raise ValueError(f"unknown product in poll_interval_s: {product!r}")
                try:
                    intervals[product] = checked_poll_interval(product, value)
                except ValueError:
                    raise ValueError(
                        f"poll_interval_s[{product!r}] must be a finite positive number"
                    ) from None
            intervals = MappingProxyType(intervals)
        object.__setattr__(self, "poll_interval_s", intervals)
        if self.tier_label is not None and not isinstance(self.tier_label, str):
            raise ValueError("tier_label must be a string")
        object.__setattr__(self, "host_managed", bool(self.host_managed))

    @classmethod
    def from_mapping(cls, data: Optional[Mapping[str, Any]]) -> Optional["RuntimeLimits"]:
        if not data:
            return None
        if not isinstance(data, Mapping):
            raise ValueError("runtime_limits must be an object")
        return cls(
            symbol_caps=data.get("symbol_caps"),
            market_data_mode=data.get("market_data_mode") or "poll",
            poll_interval_s=data.get("poll_interval_s"),
            tier_label=data.get("tier_label"),
        )

    def interval_for(self, product: str) -> float:
        if self.poll_interval_s and product in self.poll_interval_s:
            return float(self.poll_interval_s[product])
        return float(DEFAULT_POLL_INTERVAL_S[product])

    def cap_for(self, product: str) -> Optional[int]:
        if self.symbol_caps is None:
            return None
        return self.symbol_caps.get(product)


DEFAULT_RUNTIME_LIMITS = RuntimeLimits()


class SymbolBudget:

    def __init__(self, caps: Optional[Mapping[str, int]] = None):
        normalized = normalize_caps(caps)
        self._caps: Optional[Dict[str, int]] = dict(normalized) if normalized is not None else None
        self._owners: Dict[str, Dict[str, List[str]]] = {p: {} for p in PRODUCTS}
        self._wanted: Dict[str, Dict[str, List[str]]] = {p: {} for p in PRODUCTS}
        self._owner_held: Dict[str, Dict[str, Set[str]]] = {p: {} for p in PRODUCTS}
        self._held: Dict[str, Set[str]] = {p: set() for p in PRODUCTS}
        self._slot_seq: Dict[str, Dict[Tuple[str, str], int]] = {p: {} for p in PRODUCTS}
        self._free_seq: Dict[str, Dict[Tuple[str, str], int]] = {p: {} for p in PRODUCTS}
        self._static: Dict[str, Set[str]] = {p: set() for p in PRODUCTS}
        self._holdings_incomplete: Dict[str, bool] = {p: False for p in PRODUCTS}
        self._seq = 0
        self.version = 0
        self._lock = threading.RLock()

    def cap_for(self, product: str) -> Optional[int]:
        if self._caps is None:
            return None
        return self._caps.get(product)

    def _is_free(self, product: str, owner: str, sym: str) -> bool:
        return (sym in self._held[product] or sym in self._owner_held[product].get(owner, ())
                or (self._holdings_incomplete[product] and sym in self._static[product]))

    def _counted(self, product: str, exclude_owner: Optional[str] = None) -> Set[str]:
        counted: Set[str] = set()
        for owner, symbols in self._owners[product].items():
            if owner == exclude_owner:
                continue
            counted.update(s for s in symbols if not self._is_free(product, owner, s))
        return counted

    def is_admitted(self, product: str, symbol: Any) -> bool:
        sym = normalize_symbol(symbol)
        if sym is None or product not in self._owners:
            return False
        with self._lock:
            return any(sym in symbols for symbols in self._owners[product].values())

    def admitted(self, product: str) -> List[str]:
        with self._lock:
            seen: Dict[str, None] = {}
            for symbols in self._owners.get(product, {}).values():
                for s in symbols:
                    seen.setdefault(s, None)
            return list(seen)

    def admitted_for(self, product: str, owner: str) -> List[str]:
        with self._lock:
            return list(self._owners.get(product, {}).get(owner, ()))

    def counted_symbols(self, product: str) -> List[str]:
        with self._lock:
            first: Dict[str, int] = {}
            for (_owner, sym), n in self._slot_seq.get(product, {}).items():
                first[sym] = min(n, first.get(sym, n))
            return sorted(self._counted(product), key=lambda s: first.get(s, 0))

    def usage(self) -> Dict[str, Dict[str, Optional[int]]]:
        with self._lock:
            out: Dict[str, Dict[str, Optional[int]]] = {}
            for product in PRODUCTS:
                if not self._owners[product]:
                    continue
                out[product] = {"used": len(self._counted(product)), "cap": self.cap_for(product)}
            return out

    @staticmethod
    def _clean(symbols: Iterable[Any]) -> List[str]:
        out: List[str] = []
        for raw in symbols:
            sym = normalize_symbol(raw)
            if sym and sym not in out:
                out.append(sym)
        return out

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _store(self, product: str, owner: str, admitted: List[str]) -> None:
        if admitted:
            self._owners[product][owner] = admitted
        else:
            self._owners[product].pop(owner, None)

    def _restamp(self, product: str) -> None:
        admitted_now = {
            (owner, sym) for owner, symbols in self._owners[product].items() for sym in symbols
        }
        slot_seq = self._slot_seq[product]
        for key in list(slot_seq):
            if key not in admitted_now:
                del slot_seq[key]
        for owner, symbols in self._owners[product].items():
            for sym in symbols:
                if not self._is_free(product, owner, sym) and (owner, sym) not in slot_seq:
                    slot_seq[(owner, sym)] = self._next_seq()
        free_now = {
            (owner, sym)
            for owner, symbols in self._owners[product].items()
            for sym in symbols
            if self._is_free(product, owner, sym)
        }
        free_seq = self._free_seq[product]
        for key in list(free_seq):
            if key not in free_now:
                del free_seq[key]
        for owner, symbols in self._owners[product].items():
            for sym in symbols:
                if (owner, sym) in free_now and (owner, sym) not in free_seq:
                    free_seq[(owner, sym)] = self._next_seq()
        self.version += 1

    def _readmit_locked(self, product: str) -> None:
        cap = self.cap_for(product)
        wanted = self._wanted[product]
        prev = {owner: list(symbols) for owner, symbols in self._owners[product].items()}
        slot_seq = dict(self._slot_seq[product])
        free_seq = dict(self._free_seq[product])
        new: Dict[str, Set[str]] = {owner: set() for owner in wanted}
        counted: Set[str] = set()

        def take(owner: str, sym: str) -> bool:
            if sym in counted:
                new[owner].add(sym)
                return True
            if cap is None or len(counted) < cap:
                counted.add(sym)
                new[owner].add(sym)
                return True
            return False

        for owner, symbols in wanted.items():
            for sym in symbols:
                if self._is_free(product, owner, sym):
                    new[owner].add(sym)
        static = self._static[product]
        for owner, symbols in wanted.items():
            for sym in symbols:
                if sym in static and sym not in new[owner]:
                    take(owner, sym)
        keep: List[Tuple[int, int, str, str]] = []
        for owner, symbols in prev.items():
            want = wanted.get(owner, ())
            for sym in symbols:
                if sym not in want or sym in new[owner]:
                    continue
                if (owner, sym) in slot_seq:
                    keep.append((0, slot_seq[(owner, sym)], owner, sym))
                else:
                    keep.append((1, free_seq.get((owner, sym), 0), owner, sym))
        for _cls, _seq, owner, sym in sorted(keep):
            take(owner, sym)
        for owner, symbols in wanted.items():
            for sym in symbols:
                if sym not in new[owner]:
                    take(owner, sym)
        for owner, symbols in wanted.items():
            self._store(product, owner, [s for s in symbols if s in new[owner]])
        self._restamp(product)

    def set_static(self, counts: Optional[Mapping[str, Any]]) -> None:
        sets: Dict[str, Set[str]] = {}
        for product in PRODUCTS:
            entry = (counts or {}).get(product) if isinstance(counts, Mapping) else None
            syms = entry.get("symbols") if isinstance(entry, Mapping) else entry
            if isinstance(syms, str):
                syms = [syms]
            sets[product] = set(self._clean(syms)) if isinstance(syms, (list, tuple, set, frozenset)) else set()
        with self._lock:
            for product in PRODUCTS:
                if sets[product] == self._static[product]:
                    continue
                self._static[product] = sets[product]
                if self._wanted[product]:
                    self._readmit_locked(product)

    def set_held(
        self,
        product: str,
        held: Optional[Iterable[Any]] = None,
        owner_held: Optional[Mapping[str, Iterable[Any]]] = None,
        incomplete: Optional[bool] = None,
    ) -> bool:
        if product not in self._owners:
            raise ValueError(f"unknown product: {product!r}")
        held_set = set(self._clean(held)) if held is not None else None
        owner_sets = {o: set(self._clean(s)) for o, s in (owner_held or {}).items()}
        with self._lock:
            changed = False
            if incomplete is not None and bool(incomplete) != self._holdings_incomplete[product]:
                self._holdings_incomplete[product] = bool(incomplete)
                changed = True
            if held_set is not None and held_set != self._held[product]:
                self._held[product] = held_set
                changed = True
            for owner, own in owner_sets.items():
                if owner in self._wanted[product] and own != self._owner_held[product].get(owner, set()):
                    self._owner_held[product][owner] = own
                    changed = True
            if changed:
                self._readmit_locked(product)
            return changed

    def admit(
        self,
        product: str,
        owner: str,
        symbols_in_order: Iterable[Any],
        held: Iterable[Any] = (),
    ) -> Tuple[List[str], List[str]]:
        if product not in self._owners:
            raise ValueError(f"unknown product: {product!r}")
        wanted = self._clean(symbols_in_order)
        own_held = set(self._clean(held))
        with self._lock:
            self._wanted[product][owner] = wanted
            self._owner_held[product][owner] = own_held
            counted = self._counted(product, exclude_owner=owner)
            cap = self.cap_for(product)
            admitted: List[str] = []
            dropped: List[str] = []
            for sym in wanted:
                if self._is_free(product, owner, sym) or sym in counted:
                    admitted.append(sym)
                elif cap is None or len(counted) < cap:
                    admitted.append(sym)
                    counted.add(sym)
                else:
                    dropped.append(sym)
            self._store(product, owner, admitted)
            self._restamp(product)
            static = self._static[product]
            if any(sym in static for sym in dropped) and any(
                sym not in static for sym in self._counted(product)
            ):
                self._readmit_locked(product)
                admitted = list(self._owners[product].get(owner, ()))
                dropped = [sym for sym in wanted if sym not in admitted]
            return admitted, dropped

    def release(self, owner: str) -> None:
        with self._lock:
            for product in PRODUCTS:
                self._wanted[product].pop(owner, None)
                self._owner_held[product].pop(owner, None)
                if self._owners[product].pop(owner, None) is not None:
                    self._restamp(product)


__all__ = [
    "MARKET_DATA_MODES",
    "DEFAULT_POLL_INTERVAL_S",
    "MIN_POLL_INTERVAL_S",
    "checked_poll_interval",
    "RuntimeLimits",
    "DEFAULT_RUNTIME_LIMITS",
    "SymbolBudget",
]
