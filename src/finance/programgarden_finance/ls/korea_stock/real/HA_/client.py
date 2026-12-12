
from __future__ import annotations

from typing import Callable, List
from .blocks import HA_RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealHA_():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_ha__symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="HA_")

    def remove_ha__symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="HA_")

    def on_ha__message(self, listener: Callable[[HA_RealResponse], None]):
        return self._parent._on_message("HA_", listener)

    def on_remove_ha__message(self, listener=None):
        return self._parent._on_remove_message("HA_", listener)
