
from typing import Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr
from requests import Response

from ....models import OAuthRequestHeader, OAuthResponseHeader, SetupOptions


class TokenRequestHeader(OAuthRequestHeader):
    pass


class TokenResponseHeader(OAuthResponseHeader):
    pass


class TokenInBlock(BaseModel):

    grant_type: Literal["client_credentials"] = Field(
        default="client_credentials",
        title="권한부여 Type (Grant type)",
        description="OAuth grant type. LS source declares this as fixed literal 'client_credentials'.",
        examples=["client_credentials"],
    )
    appkey: str = Field(
        ...,
        title="앱Key (App key)",
        description="Customer-issued LS Securities app key.",
        examples=["YOUR_APP_KEY"],
    )
    appsecretkey: str = Field(
        ...,
        title="앱비밀Key (App secret key)",
        description="Customer-issued LS Securities app secret key.",
        examples=["YOUR_APP_SECRET"],
    )
    scope: Literal["oob"] = Field(
        default="oob",
        title="scope (Scope)",
        description="OAuth scope. LS source declares this as fixed literal 'oob'.",
        examples=["oob"],
    )


class TokenRequest(BaseModel):

    header: TokenRequestHeader = TokenRequestHeader(content_type="application/x-www-form-urlencoded")
    body: TokenInBlock
    options: SetupOptions = SetupOptions(
        rate_limit_count=10,
        rate_limit_seconds=1,
        on_rate_limit="wait",
        rate_limit_key="token"
    )


class TokenOutBlock(BaseModel):

    access_token: str = Field(
        ...,
        title="접근토큰 (Access token)",
        description="Bearer access token used in subsequent LS Securities REST / WebSocket calls.",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )
    expires_in: int = Field(
        ...,
        title="유효기간(초) (Lifetime in seconds)",
        description="Access-token lifetime in seconds per LS source. Exact value not asserted.",
        examples=[86400],
    )
    scope: Literal["oob"] = Field(
        ...,
        title="scope (Scope)",
        description="OAuth scope. LS source declares this as fixed literal 'oob'.",
        examples=["oob"],
    )
    token_type: Literal["Bearer"] = Field(
        ...,
        title="토큰 유형 (Token type)",
        description="Token type. LS source declares this as fixed literal 'Bearer'.",
        examples=["Bearer"],
    )


class TokenResponse(BaseModel):

    header: Optional[TokenResponseHeader]
    block: Optional[TokenOutBlock]
    status_code: Optional[int] = Field(
        default=None,
        title="HTTP 상태 코드 (HTTP status)",
        description=(
            "HTTP status returned by the LS token endpoint. None when the request never "
            "reached the server (connection error, timeout) or failed before it was sent."
        ),
        examples=[200, 403],
    )
    error_msg: Optional[str] = Field(
        default=None,
        title="오류 메시지 (Error message)",
        description="Why the request failed. None on success.",
        examples=["HTTP 403 Forbidden"],
    )
    error_code: Optional[str] = Field(
        default=None,
        title="LS 오류 코드 (LS error code)",
        description=(
            '``error_code`` from the LS error body, exactly as returned by LS. None when LS sent no such field.'
        ),
        examples=["IGW00103"],
    )
    error_description: Optional[str] = Field(
        default=None,
        title="LS 오류 설명 (LS error description)",
        description=(
            '``error_description`` from the LS error body, exactly as returned by LS.'
        ),
        examples=["유효하지 않은 AppKey입니다."],
    )

    _raw_data: Optional[Response] = PrivateAttr(default=None)

    @property
    def raw_data(self) -> Optional[Response]:
        return self._raw_data

    @raw_data.setter
    def raw_data(self, raw_resp: Response) -> None:
        self._raw_data = raw_resp
