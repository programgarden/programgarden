
from functools import wraps
import inspect
from abc import ABCMeta


def require_korean_alias(func):

    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    wrapper._requires_korean_alias = True
    return wrapper


class EnforceKoreanAliasMeta(type):

    def __new__(cls, name, bases, attrs):
        korean_aliases = set()
        for key, value in attrs.items():
            if key.startswith('__') or not key.encode().isalnum() or key.isascii():
                continue
            korean_aliases.add(value.__name__ if callable(value) else key)

        for key, value in attrs.items():
            if not inspect.isfunction(value) or key.startswith('__'):
                continue

            if getattr(value, '_requires_korean_alias', False):

                has_korean_alias = False
                for alias_key, alias_value in attrs.items():
                    if (
                        not alias_key.startswith('__')
                        and not alias_key.isascii()
                        and callable(alias_value)
                        and alias_value.__name__ == value.__name__
                    ):
                        has_korean_alias = True
                        break

                if not has_korean_alias:
                    raise ValueError(
                        f"메서드 '{key}'는 @require_korean_alias 데코레이터가 적용되었으나 "
                        "한글 별칭이 정의되지 않았습니다."
                    )

        return super().__new__(cls, name, bases, attrs)


class EnforceKoreanAliasABCMeta(EnforceKoreanAliasMeta, ABCMeta):
    pass
