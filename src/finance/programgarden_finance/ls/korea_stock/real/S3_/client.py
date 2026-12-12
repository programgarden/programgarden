
from __future__ import annotations

from typing import Callable, List
from .blocks import S3_RealResponse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from programgarden_finance.ls.korea_stock.real import Real


class RealS3_():
    def __init__(self, parent: Real):
        self._parent = parent

    def add_s3__symbols(self, symbols: List[str]):
        return self._parent._add_message_symbols(symbols=symbols, tr_cd="S3_")

    def remove_s3__symbols(self, symbols: List[str]):
        return self._parent._remove_message_symbols(symbols=symbols, tr_cd="S3_")

    def on_s3__message(self, listener: Callable[[S3_RealResponse], None]):
        return self._parent._on_message("S3_", listener)

    def on_remove_s3__message(self, listener=None):
        return self._parent._on_remove_message("S3_", listener)
