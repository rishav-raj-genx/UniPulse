from enum import StrEnum


class ErrorCode(StrEnum):
    CONFIGURATION = "configuration_invalid"
    VALIDATION = "validation_failed"
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"


_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.CONFIGURATION: "Invalid application configuration.",
    ErrorCode.VALIDATION: "Invalid input.",
    ErrorCode.UNAUTHENTICATED: "Authentication required.",
    ErrorCode.FORBIDDEN: "Access denied.",
    ErrorCode.NOT_FOUND: "Resource not found.",
    ErrorCode.CONFLICT: "Resource conflict.",
}


class DomainError(Exception):
    def __init__(self, code: ErrorCode) -> None:
        self.code = code
        super().__init__(_MESSAGES[code])


class ConfigurationError(DomainError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.CONFIGURATION)
