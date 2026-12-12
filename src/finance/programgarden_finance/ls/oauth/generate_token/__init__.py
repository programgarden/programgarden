from .token import Token
from .token.blocks import TokenInBlock, TokenRequest, TokenRequestHeader, TokenResponseHeader
from programgarden_core.korea_alias import EnforceKoreanAliasMeta, require_korean_alias


class GenerateToken(metaclass=EnforceKoreanAliasMeta):

    @require_korean_alias
    def token(
        self,
        body: TokenInBlock
    ):

        request_data = TokenRequest(
            body=body,
        )

        return Token(request_data)

    접근토큰발급 = token
    접근토큰발급.__doc__ = "토큰을 생성합니다."


__all__ = [
    GenerateToken,
    TokenInBlock,
    TokenRequest,
    TokenRequestHeader,
    TokenResponseHeader,
    Token
]
