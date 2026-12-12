
from __future__ import annotations

from typing import Callable, List
from .blocks import NH1RealRequestBody, NH1RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealNH1():
    def __init__(self, parent: Real):
        self._parent = parent

    @staticmethod
    def _keys(symbols: List[str]) -> List[str]:
        return list(dict.fromkeys(NH1RealRequestBody(tr_key=s).tr_key for s in symbols))

    def add_nh1_symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=self._keys(symbols), tr_cd="NH1")

    def remove_nh1_symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=self._keys(symbols), tr_cd="NH1")

    def on_nh1_message(self, listener: Callable[[NH1RealResponse], None]):
        return self._parent._on_message("NH1", listener)

    def on_remove_nh1_message(self, listener=None):
        return self._parent._on_remove_message("NH1", listener)
