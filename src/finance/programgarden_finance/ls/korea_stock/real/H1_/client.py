
from __future__ import annotations

from typing import Callable, List
from .blocks import H1_RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealH1_():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_h1__symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="H1_")

    def remove_h1__symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="H1_")

    def on_h1__message(self, listener: Callable[[H1_RealResponse], None]):
        return self._parent._on_message("H1_", listener)

    def on_remove_h1__message(self, listener=None):
        return self._parent._on_remove_message("H1_", listener)
