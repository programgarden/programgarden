
from __future__ import annotations

from typing import Callable
from .blocks import SC4RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealSC4():

    def __init__(self, parent: Real):
        self._parent = parent

    def on_sc4_message(self, listener: Callable[[SC4RealResponse], None]):
        self._parent._add_real_order_korea()
        return self._parent._on_message("SC4", listener)

    def on_remove_sc4_message(self, listener=None):
        return self._parent._on_remove_message("SC4", listener)
