import asyncio
import threading
from typing import Optional
from programgarden_core.korea_alias import require_korean_alias
from programgarden_core.bases import BaseClient, SingletonClientMixin

from . import overseas_stock, overseas_futureoption, korea_stock, common, oauth, indtp

from .overseas_stock import OverseasStock
from .overseas_futureoption import OverseasFutureoption
from .korea_stock import KoreaStock
from .common import Common
from .indtp import Indtp
from .oauth.generate_token import GenerateToken
from .oauth.generate_token.token.blocks import TokenInBlock
from .token_manager import TokenManager
from programgarden_core.exceptions import AppKeyException, LoginException
from .config import URLS


class LS(SingletonClientMixin, BaseClient):

    def __init__(self):
        self.token_manager: Optional[TokenManager] = TokenManager()

        self._sync_lock = threading.RLock()
        self._async_lock: Optional[asyncio.Lock] = None

    def is_logged_in(self) -> bool:
        return self.token_manager.is_token_available()

    def _update_token_from_block(self, block) -> None:
        if not block:
            return
        with self._sync_lock:
            self.token = block
            self.token_manager.update_from_block(block)

    def set_token_provider(
        self,
        provider=None,
        *,
        async_provider=None,
    ) -> None:
        with self._sync_lock:
            self.token_manager.token_provider = provider
            self.token_manager.async_token_provider = async_provider

    @require_korean_alias
    def login(
        self,
        appkey: str = None,
        appsecretkey: str = None,
        paper_trading: bool = False,
    ) -> bool:

        if self.token_manager.has_provider():
            with self._sync_lock:
                if appkey:
                    self.token_manager.appkey = appkey
                self.token_manager.configure_trading_mode(paper_trading)
            return self.token_manager.ensure_fresh_token()

        if not appkey or not appsecretkey:
            raise AppKeyException()

        try:
            with self._sync_lock:
                self.token_manager.appkey = appkey
                self.token_manager.appsecretkey = appsecretkey
                self.token_manager.configure_trading_mode(paper_trading)

            response = GenerateToken().token(
                TokenInBlock(
                    appkey=appkey,
                    appsecretkey=appsecretkey,
                )
            ).req()

            self.token = response.block
            if response.block and response.block.access_token:
                self._update_token_from_block(response.block)
                return True

            return False

        except Exception as e:
            raise LoginException(message=str(e))

    @require_korean_alias
    async def async_login(self, appkey: str, appsecretkey: str, paper_trading: bool = False) -> bool:

        if self.token_manager.has_provider():
            if self._async_lock is None:
                with self._sync_lock:
                    if self._async_lock is None:
                        self._async_lock = asyncio.Lock()
            async with self._async_lock:
                if appkey:
                    self.token_manager.appkey = appkey
                self.token_manager.configure_trading_mode(paper_trading)
            return await self.token_manager.ensure_fresh_token_async()

        if not appkey or not appsecretkey:
            raise AppKeyException()

        try:
            if self._async_lock is None:
                with self._sync_lock:
                    if self._async_lock is None:
                        self._async_lock = asyncio.Lock()
            async with self._async_lock:
                self.token_manager.appkey = appkey
                self.token_manager.appsecretkey = appsecretkey
                self.token_manager.configure_trading_mode(paper_trading)

            response = await GenerateToken().token(
                TokenInBlock(
                    appkey=appkey,
                    appsecretkey=appsecretkey,
                )
            ).req_async()

            if response.block and response.block.access_token:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(None, self._update_token_from_block, response.block)
                return True

            return False

        except Exception as e:
            raise LoginException(message=str(e))

    로그인 = login
    로그인.__doc__ = "로그인을 수행합니다. appkey와 appsecretkey를 입력해야 합니다."

    비동기로그인 = async_login
    비동기로그인.__doc__ = "비동기로 로그인을 수행합니다. appkey와 appsecretkey를 입력해야 합니다."

    @require_korean_alias
    def overseas_stock(self) -> OverseasStock:

        if not self.ensure_token():
            raise LoginException("토큰이 유효하지 않습니다.")

        return OverseasStock(
            token_manager=self.token_manager,
        )

    해외주식 = overseas_stock
    해외주식.__doc__ = "해외 주식 데이터를 조회합니다."

    @require_korean_alias
    def overseas_futureoption(self) -> OverseasFutureoption:

        if not self.ensure_token():
            raise LoginException("토큰이 유효하지 않습니다.")

        return OverseasFutureoption(
            token_manager=self.token_manager,
        )

    해외선물 = overseas_futureoption
    해외선물.__doc__ = "해외 선물 데이터를 조회합니다."

    @require_korean_alias
    def korea_stock(self) -> KoreaStock:

        if not self.ensure_token():
            raise LoginException("토큰이 유효하지 않습니다.")

        return KoreaStock(
            token_manager=self.token_manager,
        )

    국내주식 = korea_stock
    국내주식.__doc__ = "국내 주식 데이터를 조회합니다."

    @require_korean_alias
    def indtp(self) -> Indtp:

        if not self.ensure_token():
            raise LoginException("토큰이 유효하지 않습니다.")

        return Indtp(
            token_manager=self.token_manager,
        )

    업종 = indtp
    업종.__doc__ = "국내 업종(indtp) 지수 시세/기간추이/구성종목을 조회합니다."

    @require_korean_alias
    def common(self) -> Common:

        if not self.ensure_token():
            raise LoginException("토큰이 유효하지 않습니다.")

        return Common(
            token_manager=self.token_manager,
        )

    공용 = common
    공용.__doc__ = "broker credential 타입과 무관한 공용 실시간 TR(JIF 등)을 조회합니다."

    def ensure_token(self, force_refresh: bool = False) -> bool:
        if not self.token_manager:
            return False
        return self.token_manager.ensure_fresh_token(force_refresh)

    async def async_ensure_token(self, force_refresh: bool = False) -> bool:
        if not self.token_manager:
            return False
        return await self.token_manager.ensure_fresh_token_async(force_refresh)

    async def close(self) -> None:
        if not self.token_manager:
            return
        tm_id = id(self.token_manager)
        for product_cls in (OverseasStock, OverseasFutureoption, KoreaStock):
            try:
                real = product_cls._real_instances.get(tm_id)
            except Exception:
                real = None
            if real is None:
                continue
            try:
                await real.close(force=True)
            except Exception:
                pass
            finally:
                try:
                    product_cls._real_instances.pop(tm_id, None)
                except Exception:
                    pass


__all__ = [
    LS,
    OverseasStock,
    OverseasFutureoption,
    KoreaStock,
    Common,
    Indtp,
    GenerateToken,
    URLS,
    TokenManager,

    overseas_stock,
    overseas_futureoption,
    korea_stock,
    common,
    oauth,
    indtp,
]
