
from __future__ import annotations

from typing import Callable, List
from .blocks import K3_RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealK3_():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_k3__symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="K3_")

    def remove_k3__symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="K3_")

    def on_k3__message(self, listener: Callable[[K3_RealResponse], None]):
        return self._parent._on_message("K3_", listener)

    def on_remove_k3__message(self, listener=None):
        return self._parent._on_remove_message("K3_", listener)
