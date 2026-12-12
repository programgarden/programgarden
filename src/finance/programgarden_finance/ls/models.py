
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

from programgarden_finance.ls.token_manager import TokenManager


class SetupOptions(BaseModel):
    rate_limit_count: int = Field(
        1,
        title="Rate Limit 횟수",
        description="기간(rate_limit_seconds) 내 허용되는 최대 요청 수"
    )
    rate_limit_seconds: float = Field(
        1,
        gt=0,
        title="Rate Limit 기간(초)",
        description="rate_limit_count가 적용되는 기간(초). 소수도 받습니다 (예: 1.5)."
    )
    on_rate_limit: Literal["stop", "wait"] = Field(
        "stop",
        title="Rate Limit 동작",
        description='제한 초과 시 동작: "stop"은 중단(에러), "wait"은 대기 후 재시도'
    )
    rate_limit_key: str = Field(
        None,
        title="Rate Limit 키",
        description="여러 인스턴스 간에 rate limit 상태를 공유하기 위한 키 (기본값: None)"
    )
    rate_limit_from_reply: bool = Field(
        default=False,
        title="응답 기준 간격",
        description=(
            "True 면 같은 키의 다음 호출을 직전 호출의 응답을 받은 때부터 rate_limit_seconds 뒤에 보냅니다 "
            "(기본 False = 보낸 때부터). LS 는 처리가 늦은 호출을 늦게 세어, 보낸 때부터 1초 간격이어도 "
            "IGW00201 거절이 납니다."
        ),
    )

    account_rate_limit_count: Optional[int] = Field(
        default=None,
        title="계정 누적 Rate Limit 횟수",
        description="계정 단위 누적 제한 횟수. LS 는 모든 TR 을 계정 단위로 합산 제한하므로, 셋(count/seconds/key)을 모두 지정하면 per-TR 게이트에 더해 계정 누적 게이트가 활성화됩니다.",
    )
    account_rate_limit_seconds: Optional[int] = Field(
        default=None,
        title="계정 누적 Rate Limit 기간(초)",
        description="account_rate_limit_count 가 적용되는 기간(초).",
    )
    account_rate_limit_key: Optional[str] = Field(
        default=None,
        title="계정 Rate Limit 키",
        description="계정 식별 키(예: account_no). 지정 시 같은 계정의 모든 TR 요청이 하나의 누적 버킷을 공유합니다. (기본값: None = 비활성)",
    )

    transient_retries: Optional[int] = Field(
        default=None,
        ge=0,
        le=3,
        title="일시 실패 재시도 횟수",
        description=(
            "조회 TR 의 일시 실패(5xx·429·타임아웃) 간격 재시도 횟수. None 이면 기본 사다리"
            "(0.5/1.5/3.0초)를 그대로 쓰고, 0 이면 재시도하지 않으며 그 경우 '재시도 소진 후 "
            "토큰 재발급'도 하지 않습니다. 호출 간격을 직접 조절하는 플랫폼 호출자는 0 을 씁니다. "
            "주문 TR 은 이 값과 무관하게 일시 실패를 재시도하지 않습니다."
        ),
    )

    log_failures: bool = Field(
        default=True,
        title="실패 로그 기록",
        description=(
            "요청 실패·일시 실패 재시도 때 요청마다 로그를 남길지 여부. 기본 True. "
            "고정 속도로 도는 배경 시세 조회(poller)는 False 로 두고 실패를 묶어서 따로 요약합니다."
        ),
    )

    token_manager: Optional[TokenManager] = Field(
        default=None,
        title="Token Manager",
        description="현재 요청에 사용되는 토큰 관리자",
        exclude=True,
        repr=False,
    )

    model_config = ConfigDict(
        arbitrary_types_allowed=True
    )


class OAuthRequestHeader(BaseModel):
    content_type: str = Field(
        ...,
        alias="Content-Type",
        title="요청 콘텐츠 타입",
        description='LS증권 제공 API를 호출하기 위한 Request Body 데이터 포맷으로 "application/x-www-form-urlencoded 설정"'
    )

    model_config = ConfigDict(
        populate_by_name=True
    )


class OAuthResponseHeader(BaseModel):
    content_type: str = Field(
        ...,
        alias="Content-Type",
        title="응답 콘텐츠 타입",
        description="컨텐츠타입 (실제 HTTP 헤더: Content-Type)"
    )

    model_config = ConfigDict(
        populate_by_name=True
    )


class BlockRequestHeader(BaseModel):
    content_type: str = Field(
        ..., alias="Content-Type",
        title="요청 콘텐츠 타입",
        description='LS증권 제공 API를 호출하기 위한 Request Body 데이터 포맷으로 "application/json; charset=utf-8 설정"'
    )
    authorization: str = Field(
        ...,
        title="인증 헤더",
        description='발급한 AccessToken, 예: "Bearer {access_token}"'
    )

    tr_cd: str = Field(
        ...,
        title="거래CD",
        description="LS증권거래코드, 예: COSAQ00102"
    )

    tr_cont: Literal["Y", "N"] = Field(
        ...,
        title="연속거래여부",
        description="Y: 연속거래, N: 단건거래"
    )

    tr_cont_key: str = Field(
        ...,
        title="연속거래Key",
        description="연속일 경우 그전에 내려온 연속 키값 올림"
    )

    mac_address: str = Field(
        ...,
        title="MAC 주소",
        description="선택적, 필요시 사용"
    )

    model_config = ConfigDict(
        populate_by_name=True
    )


class BlockResponseHeader(BaseModel):
    content_type: str = Field(
        ...,
        alias="Content-Type",
        title="응답 콘텐츠 타입",
        description="컨텐츠타입 (실제 HTTP 헤더: Content-Type)"
    )
    tr_cd: str = Field(
        ...,
        title="거래CD",
        description="LS증권거래코드"
    )
    tr_cont: str = Field(
        ...,
        title="연속거래여부",
        description="Y: 연속거래, N: 단건거래"
    )
    tr_cont_key: str = Field(
        ...,
        title="연속거래Key",
        description="연속일 경우 그전에 내려온 연속 키값 올림"
    )

    model_config = ConfigDict(
        populate_by_name=True
    )


class BlockRealRequestHeader(BaseModel):

    token: str = Field(..., description="Access Token")
    tr_type: str = Field(..., description="1:계좌등록,2:계좌해제,3:실시간시세등록,4:실시간시세해제")


class BlockRealResponseHeader(BaseModel):

    tr_cd: str = Field(..., description="거래 CD")
    tr_key: Optional[str] = Field(None, description="응답 종목 코드 + padding(공백12자리)")
    tr_type: Optional[str] = Field(None, description="1:계좌등록,2:계좌해제,3:실시간시세등록,4:실시간시세해제")
    rsp_cd: Optional[str] = Field(None, description="응답 코드")
    rsp_msg: Optional[str] = Field(None, description="응답 메시지")
