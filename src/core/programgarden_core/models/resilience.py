
from enum import Enum
from typing import List, Optional, Dict, Any
from datetime import datetime
from dataclasses import dataclass, field
import logging
from pydantic import BaseModel, Field, model_validator


class RetryableError(str, Enum):
    """재시도 가능한 에러 유형"""
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    NETWORK_ERROR = "network_error"
    SERVER_ERROR = "server_error"
    PARSE_ERROR = "parse_error"


class FallbackMode(str, Enum):
    """실패 시 동작 모드"""
    ERROR = "error"
    SKIP = "skip"
    DEFAULT_VALUE = "default_value"


class RetryConfig(BaseModel):
    """
    재시도 설정

    Attributes:
        enabled: 재시도 활성화 여부
        max_retries: 최대 재시도 횟수 (0~10)
        base_delay: 기본 대기 시간 (초)
        exponential_backoff: 지수 백오프 적용 여부
        max_delay: 최대 대기 시간 (초)
        retry_on: 재시도할 에러 유형 목록
    """
    enabled: bool = False
    max_retries: int = Field(default=3, ge=0, le=10)
    base_delay: float = Field(default=1.0, ge=0.1, le=30.0)
    exponential_backoff: bool = True
    max_delay: float = Field(default=30.0, ge=1.0, le=120.0)
    retry_on: List[RetryableError] = Field(
        default_factory=lambda: [
            RetryableError.TIMEOUT,
            RetryableError.RATE_LIMIT,
            RetryableError.NETWORK_ERROR,
            RetryableError.SERVER_ERROR,
        ]
    )


class FallbackConfig(BaseModel):
    """
    실패 처리 설정

    Attributes:
        mode: 실패 시 동작 모드
        default_value: mode=DEFAULT_VALUE일 때 반환할 값
    """
    mode: FallbackMode = FallbackMode.ERROR
    default_value: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def _validate_default_value(self) -> "FallbackConfig":
        if self.mode == FallbackMode.DEFAULT_VALUE and self.default_value is None:
            raise ValueError(
                "fallback.mode='default_value'일 때 default_value는 필수입니다. "
                "예: default_value={'action': 'hold', 'reason': 'API 실패'}"
            )
        if self.mode != FallbackMode.DEFAULT_VALUE and self.default_value is not None:
            logging.getLogger("programgarden_core.resilience").warning(
                "fallback.mode='%s'에서 default_value가 설정되어 있지만 무시됩니다.",
                self.mode.value,
            )
        return self


class ResilienceConfig(BaseModel):
    """
    통합 복원력 설정 (Retry + Fallback)

    Attributes:
        retry: 재시도 설정
        fallback: 실패 처리 설정

    Example:
        # 기본 설정 (재시도 비활성화, 실패 시 중단)
        ResilienceConfig()

        # 재시도 3회, 실패 시 건너뛰기
        ResilienceConfig(
            retry=RetryConfig(enabled=True, max_retries=3),
            fallback=FallbackConfig(mode=FallbackMode.SKIP),
        )

        # 재시도 5회, 실패 시 기본값 반환
        ResilienceConfig(
            retry=RetryConfig(enabled=True, max_retries=5),
            fallback=FallbackConfig(
                mode=FallbackMode.DEFAULT_VALUE,
                default_value={"action": "hold", "reason": "API 실패"},
            ),
        )
    """
    retry: RetryConfig = Field(default_factory=RetryConfig)
    fallback: FallbackConfig = Field(default_factory=FallbackConfig)

    @model_validator(mode="after")
    def _validate_cross_config(self) -> "ResilienceConfig":
        logger = logging.getLogger("programgarden_core.resilience")
        if self.retry.enabled and self.retry.max_retries == 0:
            logger.warning(
                "retry.enabled=True이지만 max_retries=0이므로 재시도가 실행되지 않습니다."
            )
        return self


@dataclass
class RetryEvent:
    job_id: str
    node_id: str
    attempt: int
    max_retries: int
    error_type: RetryableError
    error_message: str
    next_retry_in: float
    timestamp: datetime = field(default_factory=datetime.utcnow)


__all__ = [
    "RetryableError",
    "FallbackMode",
    "RetryConfig",
    "FallbackConfig",
    "ResilienceConfig",
    "RetryEvent",
]
