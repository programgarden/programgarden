
from __future__ import annotations

from typing import Callable, List
from .blocks import IJ_RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealIJ_():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_ij__symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="IJ_")

    def remove_ij__symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="IJ_")

    def on_ij__message(self, listener: Callable[[IJ_RealResponse], None]):
        return self._parent._on_message("IJ_", listener)

    def on_remove_ij__message(self, listener=None):
        return self._parent._on_remove_message("IJ_", listener)
