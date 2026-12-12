
from typing import Optional, Any


class ProgramGardenError(Exception):

    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        node_id: Optional[str] = None,
        field: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.node_id = node_id
        self.field = field


class ExecutionError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        job_id: Optional[str] = None,
        node_id: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.job_id = job_id
        self.node_id = node_id


class CredentialError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        credential_id: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.credential_id = credential_id


class PluginError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        plugin_id: Optional[str] = None,
        version: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.plugin_id = plugin_id
        self.version = version


class ConnectionError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        provider: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.provider = provider


class OrderError(ProgramGardenError):

    def __init__(
        self,
        message: str,
        order_id: Optional[str] = None,
        symbol: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.order_id = order_id
        self.symbol = symbol


class BalanceUnavailableError(ExecutionError):

    def __init__(
        self,
        message: str = "Account balance is unavailable (partial fetch failure).",
        node_id: Optional[str] = None,
        failure_codes: Optional[list] = None,
        failure_reason: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        details = dict(details or {})
        if failure_codes is not None:
            details.setdefault("failure_codes", failure_codes)
        if failure_reason is not None:
            details.setdefault("failure_reason", failure_reason)
        super().__init__(message, node_id=node_id, details=details)
        self.failure_codes = failure_codes or []
        self.failure_reason = failure_reason


class ConditionEvaluationError(ExecutionError):

    def __init__(
        self,
        message: str = "Condition operand is None on a numeric comparison.",
        node_id: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, node_id=node_id, details=details)


class MissingDependencyError(ExecutionError):

    def __init__(
        self,
        message: str,
        extra: Optional[str] = None,
        package: Optional[str] = None,
        install_hint: Optional[str] = None,
        transitive: bool = False,
        node_id: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        d = {
            "code": "MISSING_OPTIONAL_DEPENDENCY",
            "extra": extra,
            "package": package,
            "install_hint": install_hint,
            "transitive": transitive,
        }
        d.update(details or {})
        super().__init__(message, node_id=node_id, details=d)
        self.extra = extra
        self.package = package
        self.install_hint = install_hint
        self.transitive = transitive


class SymbolCapExceeded(ValidationError):

    code = "SYMBOL_CAP_EXCEEDED"

    def __init__(
        self,
        user_message: str,
        violations: Optional[list] = None,
        details: Optional[dict] = None,
    ):
        d = {"code": self.code, "violations": list(violations or [])}
        d.update(details or {})
        super().__init__(user_message, details=d)
        self.user_message = user_message
        self.violations = list(violations or [])


class DuplicateJobIdError(ProgramGardenError):

    def __init__(
        self,
        message: str = "이미 사용 중인 job_id입니다.",
        job_id: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message, details)
        self.job_id = job_id


class FinanceError(Exception):

    def __init__(
        self,
        message: str = "알 수 없는 금융 오류가 발생했습니다.",
        code: str = "FINANCE_ERROR",
        data: Optional[dict] = None,
    ):
        self.code: str = code
        self.message: str = message
        self.data: dict = dict(data or {})
        super().__init__(message)

    def to_payload(self, extra: Optional[dict] = None) -> dict:
        payload_data = dict(self.data)
        if extra:
            payload_data.update(extra)
        return {
            "code": self.code,
            "message": self.message,
            "data": payload_data,
        }


class AppKeyException(FinanceError):

    def __init__(
        self,
        message: str = "appkey 또는 secretkey가 존재하지 않습니다.",
        code: str = "APPKEY_NOT_FOUND",
        data: Optional[dict] = None,
    ):
        super().__init__(message=message, code=code, data=data)


class LoginException(FinanceError):

    def __init__(
        self,
        message: str = "로그인에 실패했습니다.",
        code: str = "LOGIN_ERROR",
        data: Optional[dict] = None,
    ):
        super().__init__(message=message, code=code, data=data)


class TokenException(FinanceError):

    def __init__(
        self,
        message: str = "토큰 발급에 실패했습니다.",
        code: str = "TOKEN_ERROR",
        data: Optional[dict] = None,
    ):
        super().__init__(message=message, code=code, data=data)


class TokenNotFoundException(FinanceError):

    def __init__(
        self,
        message: str = "토큰이 존재하지 않습니다.",
        code: str = "TOKEN_NOT_FOUND",
        data: Optional[dict] = None,
    ):
        super().__init__(message=message, code=code, data=data)


class TrRequestDataNotFoundException(FinanceError):

    def __init__(
        self,
        message: str = "TR 요청 데이터가 존재하지 않습니다.",
        code: str = "TR_REQUEST_DATA_NOT_FOUND",
        data: Optional[dict] = None,
    ):
        super().__init__(message=message, code=code, data=data)
