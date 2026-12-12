
from abc import ABC, abstractmethod
from typing import Any

from ..korea_alias import EnforceKoreanAliasABCMeta, require_korean_alias
from .products import BaseOverseasStock, BaseOverseasFutureoption


class BaseClient(ABC, metaclass=EnforceKoreanAliasABCMeta):

    @abstractmethod
    def is_logged_in(self) -> bool:
        """"""

    @abstractmethod
    @require_korean_alias
    def login(self, **kwargs: Any) -> bool:
        """"""

    @abstractmethod
    @require_korean_alias
    async def async_login(self, **kwargs: Any) -> bool:
        """"""

    @abstractmethod
    @require_korean_alias
    def overseas_stock(self) -> BaseOverseasStock:
        """"""

    @abstractmethod
    @require_korean_alias
    def overseas_futureoption(self) -> BaseOverseasFutureoption:
        """"""

    로그인 = login
    비동기로그인 = async_login
    해외주식 = overseas_stock
    해외선물 = overseas_futureoption
