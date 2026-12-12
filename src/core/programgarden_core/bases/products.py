
from abc import ABC, abstractmethod
from ..korea_alias import EnforceKoreanAliasABCMeta, require_korean_alias
from .components import BaseAccno, BaseChart, BaseMarket, BaseOrder, BaseReal


class BaseOverseasStock(ABC, metaclass=EnforceKoreanAliasABCMeta):

    @abstractmethod
    @require_korean_alias
    def accno(self) -> BaseAccno:
        pass

    @abstractmethod
    @require_korean_alias
    def chart(self) -> BaseChart:
        pass

    @abstractmethod
    @require_korean_alias
    def market(self) -> BaseMarket:
        pass

    @abstractmethod
    @require_korean_alias
    def order(self) -> BaseOrder:
        pass

    @abstractmethod
    @require_korean_alias
    def real(self) -> BaseReal:
        pass

    계좌 = accno
    차트 = chart
    시세 = market
    주문 = order
    실시간 = real


class BaseOverseasFutureoption(ABC, metaclass=EnforceKoreanAliasABCMeta):

    @abstractmethod
    @require_korean_alias
    def accno(self) -> BaseAccno:
        pass

    @abstractmethod
    @require_korean_alias
    def chart(self) -> BaseChart:
        pass

    @abstractmethod
    @require_korean_alias
    def market(self) -> BaseMarket:
        pass

    @abstractmethod
    @require_korean_alias
    def order(self) -> BaseOrder:
        pass

    @abstractmethod
    @require_korean_alias
    def real(self) -> BaseReal:
        pass

    계좌 = accno
    차트 = chart
    시세 = market
    주문 = order
    실시간 = real
