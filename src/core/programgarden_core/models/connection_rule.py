
from typing import Optional, List, Literal
from pydantic import BaseModel, Field
from enum import Enum


REALTIME_SOURCE_NODE_TYPES: List[str] = [
    "OverseasStockRealMarketDataNode",
    "OverseasFuturesRealMarketDataNode",
    "OverseasStockRealAccountNode",
    "OverseasFuturesRealAccountNode",
    "OverseasStockRealOrderEventNode",
    "OverseasFuturesRealOrderEventNode",
]


class ConnectionSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


class ConnectionRule(BaseModel):
    deny_direct_from: List[str] = Field(
        default_factory=list,
        description="이 노드로 직접 연결을 차단할 소스 노드 타입",
    )

    required_intermediate: Optional[str] = Field(
        default=None,
        description="차단된 연결에 대해 반드시 경유해야 하는 노드 타입 (예: ThrottleNode)",
    )

    severity: ConnectionSeverity = Field(
        default=ConnectionSeverity.ERROR,
        description="위반 시 심각도",
    )

    reason: str = Field(
        default="",
        description="차단/경고 이유 (i18n 키 또는 직접 텍스트)",
    )
    suggestion: str = Field(
        default="",
        description="해결 방법 제안 (i18n 키 또는 직접 텍스트)",
    )


class RateLimitConfig(BaseModel):
    min_interval_sec: float = Field(
        default=0,
        ge=0,
        description="최소 실행 간격 (초). 0이면 제한 없음",
    )

    max_concurrent: int = Field(
        default=0,
        ge=0,
        description="최대 동시 실행 수. 0이면 제한 없음",
    )

    on_throttle: Literal["skip", "queue", "error"] = Field(
        default="skip",
        description="rate limit 도달 시 동작: skip(무시), queue(대기), error(실패)",
    )
