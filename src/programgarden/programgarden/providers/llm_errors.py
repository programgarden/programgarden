
from __future__ import annotations


class LLMError(Exception):

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        model: str = "",
    ) -> None:
        self.provider = provider
        self.model = model
        super().__init__(message)


class LLMAuthError(LLMError):
    """"""


class LLMRateLimitError(LLMError):

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        model: str = "",
        retry_after: float | None = None,
    ) -> None:
        self.retry_after = retry_after
        super().__init__(message, provider=provider, model=model)


class LLMTokenLimitError(LLMError):
    """"""


class LLMTimeoutError(LLMError):
    """"""


class LLMProviderError(LLMError):
    """"""
