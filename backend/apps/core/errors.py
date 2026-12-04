"""Domain errors (ARCHITECTURE.md s6). Services raise these; one handler maps them to the API shape."""

from __future__ import annotations


class DomainError(Exception):
    status_code = 400
    default_code = "domain_error"

    def __init__(
        self,
        message: str = "",
        *,
        code: str | None = None,
        field_errors: dict[str, list[str]] | None = None,
    ) -> None:
        super().__init__(message or self.default_code)
        self.message = message or self.default_code
        self.code = code or self.default_code
        self.field_errors = field_errors or {}


class ValidationFailed(DomainError):
    status_code = 400
    default_code = "validation_failed"


class PermissionDeniedForRole(DomainError):
    status_code = 403
    default_code = "permission_denied"


class NotFoundInBranch(DomainError):
    """Also used for records outside the caller's branches: never leak existence."""

    status_code = 404
    default_code = "not_found"


class InvariantViolation(DomainError):
    status_code = 409
    default_code = "invariant_violation"


class AccountLocked(DomainError):
    status_code = 429
    default_code = "account_locked"


class InvalidCredentials(DomainError):
    status_code = 401
    default_code = "invalid_credentials"
