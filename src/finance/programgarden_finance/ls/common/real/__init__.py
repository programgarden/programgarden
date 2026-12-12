
from programgarden_core.bases import BaseReal
from programgarden_core.korea_alias import require_korean_alias

from programgarden_finance.ls.real_base import RealRequestAbstract, DEFAULT_MAX_SUBSCRIBE_SYMBOLS
from programgarden_finance.ls.token_manager import TokenManager

from .JIF import RealJIF
from .JIF.blocks import (
    JIFRealRequest,
    JIFRealRequestHeader,
    JIFRealRequestBody,
    JIFRealResponseHeader,
    JIFRealResponseBody,
    JIFRealResponse,
)


class Real(RealRequestAbstract, BaseReal):

    def __init__(
        self,
        token_manager: TokenManager,
        reconnect: bool = True,
        recv_timeout: float = 5.0,
        ping_interval: float = 30.0,
        ping_timeout: float = 5.0,
        max_backoff: float = 60.0,
        max_subscribe_symbols: int = DEFAULT_MAX_SUBSCRIBE_SYMBOLS,
    ):
        super().__init__(
            reconnect=reconnect,
            recv_timeout=recv_timeout,
            ping_interval=ping_interval,
            ping_timeout=ping_timeout,
            max_backoff=max_backoff,
            token_manager=token_manager,
            max_subscribe_symbols=max_subscribe_symbols,
        )
        if not token_manager:
            raise ValueError("token_manager is required")
        self.token_manager = token_manager

    @require_korean_alias
    def JIF(self) -> RealJIF:
        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")
        return RealJIF(parent=self)

    장운영정보 = JIF
    장운영정보.__doc__ = "JIF 장운영정보 실시간 스트림을 요청합니다."


__all__ = [
    "Real",
    "RealJIF",
    "JIFRealRequest",
    "JIFRealRequestHeader",
    "JIFRealRequestBody",
    "JIFRealResponseHeader",
    "JIFRealResponseBody",
    "JIFRealResponse",
]
