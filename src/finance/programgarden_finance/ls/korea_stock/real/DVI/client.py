
from __future__ import annotations

from typing import Callable, List
from .blocks import DVIRealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealDVI():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_dvi_symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="DVI")

    def remove_dvi_symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="DVI")

    def on_dvi_message(self, listener: Callable[[DVIRealResponse], None]):
        return self._parent._on_message("DVI", listener)

    def on_remove_dvi_message(self, listener=None):
        return self._parent._on_remove_message("DVI", listener)
