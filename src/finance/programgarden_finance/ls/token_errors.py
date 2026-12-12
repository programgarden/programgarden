
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Optional


class TokenFailureKind(str, Enum):

    NONE = "none"
    TOKEN_INVALID = "token_invalid"
    TRANSIENT = "transient"


TOKEN_MESSAGE_PATTERNS = (
    "유효하지 않은 token",
    "기간이 만료된 token",
    "token 만료",
    "잘못된 token",
    "token expired",
    "expired token",
    "invalid token",
    "invalid access token",
    "unauthorized",
)

TOKEN_RSP_CODES: frozenset[str] = frozenset({
    "IGW00121",
    "IGW00122",
    "IGW00123",
    "IGW00124",
    "IGW00125",
    "IGW00126",
})

NON_TRANSIENT_RSP_CODES: frozenset[str] = frozenset({
    "IGW40014",
    "IGW40012",
})

_TRANSIENT_STATUSES = frozenset({408, 425, 429})


def _extract_message(resp_json: Optional[Dict[str, Any]]) -> str:
    if not isinstance(resp_json, dict):
        return ""
    parts = [
        resp_json.get("rsp_msg"),
        resp_json.get("error_msg"),
        resp_json.get("message"),
        resp_json.get("error_description"),
    ]
    return " ".join(str(p) for p in parts if p).lower()


def extract_status_code(resp: Optional[object]) -> Optional[int]:
    if resp is None:
        return None
    return getattr(resp, "status", getattr(resp, "status_code", None))


def classify_token_failure(
    resp: Optional[object],
    resp_json: Optional[Dict[str, Any]],
    exc: Optional[BaseException] = None,
) -> TokenFailureKind:
    message = _extract_message(resp_json)

    if any(pattern in message for pattern in TOKEN_MESSAGE_PATTERNS):
        return TokenFailureKind.TOKEN_INVALID

    if isinstance(resp_json, dict):
        rsp_cd = str(resp_json.get("rsp_cd") or "")
        if rsp_cd and rsp_cd in TOKEN_RSP_CODES:
            return TokenFailureKind.TOKEN_INVALID
        if rsp_cd in NON_TRANSIENT_RSP_CODES:
            return TokenFailureKind.NONE

    if exc is not None:
        return TokenFailureKind.TRANSIENT

    status = extract_status_code(resp)
    if status is None or status < 400:
        return TokenFailureKind.NONE

    if status in (401, 403):
        return TokenFailureKind.TOKEN_INVALID

    if status in _TRANSIENT_STATUSES or 500 <= status < 600:
        return TokenFailureKind.TRANSIENT

    return TokenFailureKind.NONE


class TokenReissueLimitExceeded(RuntimeError):
    """"""


__all__ = [
    "TokenFailureKind",
    "TokenReissueLimitExceeded",
    "TOKEN_MESSAGE_PATTERNS",
    "TOKEN_RSP_CODES",
    "NON_TRANSIENT_RSP_CODES",
    "classify_token_failure",
    "extract_status_code",
]
