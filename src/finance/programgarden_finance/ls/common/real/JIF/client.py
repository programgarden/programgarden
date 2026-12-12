
from __future__ import annotations

import time
from typing import TYPE_CHECKING, Callable, Dict, Optional

from .blocks import JIFRealResponse
from .constants import JANGUBUN_LABELS, JSTATUS_LABELS, resolve_jstatus, resolve_market

if TYPE_CHECKING:
    from programgarden_finance.ls.common.real import Real


class RealJIF:

    _snapshots: Dict[int, Dict[str, Dict[str, object]]] = {}

    def __init__(self, parent: "Real"):
        self._parent = parent
        self._snapshot_key = id(parent)
        RealJIF._snapshots.setdefault(self._snapshot_key, {})
        self._user_listener: Optional[Callable[[JIFRealResponse], None]] = None


    def get_snapshot(self) -> Dict[str, Dict[str, object]]:
        return dict(RealJIF._snapshots.get(self._snapshot_key, {}))

    def get_market_state(self, market: str) -> Optional[Dict[str, object]]:
        for entry in RealJIF._snapshots.get(self._snapshot_key, {}).values():
            if entry.get("market") == market:
                return dict(entry)
        return None


    def on_jif_message(self, listener: Callable[[JIFRealResponse], None]):
        self._user_listener = listener
        self._parent._on_message("JIF", self._dispatch)
        self._parent._add_message_symbols(["0"], "JIF")

    def on_remove_jif_message(self, listener=None):
        try:
            self._parent._remove_message_symbols(["0"], "JIF")
        finally:
            self._parent._on_remove_message("JIF", listener)
            self._user_listener = None


    def _dispatch(self, resp: JIFRealResponse) -> None:
        try:
            body = getattr(resp, "body", None)
            if body is not None:
                jangubun = str(getattr(body, "jangubun", "") or "")
                jstatus = str(getattr(body, "jstatus", "") or "")
                if jangubun:
                    status_info = resolve_jstatus(jstatus)
                    snap = RealJIF._snapshots.setdefault(self._snapshot_key, {})
                    snap[jangubun] = {
                        "jangubun": jangubun,
                        "market": resolve_market(jangubun),
                        "jstatus": jstatus,
                        "label": status_info["label"],
                        "is_regular_open": status_info["is_regular_open"],
                        "is_extended_open": status_info["is_extended_open"],
                        "updated_at": time.time(),
                    }
        except Exception:
            pass

        if self._user_listener is None:
            return
        try:
            self._user_listener(resp)
        except Exception:
            pass


__all__ = [
    "RealJIF",
    "JANGUBUN_LABELS",
    "JSTATUS_LABELS",
]
