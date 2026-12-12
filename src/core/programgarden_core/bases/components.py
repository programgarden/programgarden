
from abc import ABC
from ..korea_alias import EnforceKoreanAliasABCMeta


class BaseAccno(ABC, metaclass=EnforceKoreanAliasABCMeta):
    pass


class BaseChart(ABC, metaclass=EnforceKoreanAliasABCMeta):
    pass


class BaseMarket(ABC, metaclass=EnforceKoreanAliasABCMeta):
    pass


class BaseOrder(ABC, metaclass=EnforceKoreanAliasABCMeta):
    pass


class BaseReal(ABC, metaclass=EnforceKoreanAliasABCMeta):
    pass
