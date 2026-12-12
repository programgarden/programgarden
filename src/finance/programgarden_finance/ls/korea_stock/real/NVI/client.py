
from __future__ import annotations

from typing import Callable, List
from .blocks import NVIRealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealNVI():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_nvi_symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="NVI")

    def remove_nvi_symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="NVI")

    def on_nvi_message(self, listener: Callable[[NVIRealResponse], None]):
        return self._parent._on_message("NVI", listener)

    def on_remove_nvi_message(self, listener=None):
        return self._parent._on_remove_message("NVI", listener)
