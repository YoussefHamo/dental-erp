"""Domain exception hierarchy mapped to the unified API error envelope."""

from __future__ import annotations


class DomainError(Exception):
    default_code = "domain_error"
    default_status = 400

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        field_errors: dict[str, list[str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.status_code = status_code if status_code is not None else self.default_status
        self.field_errors = field_errors or {}


class ValidationFailed(DomainError):
    default_code = "validation_error"
    default_status = 400


class PermissionDeniedError(DomainError):
    default_code = "permission_denied"
    default_status = 403


class NotFoundInBranch(DomainError):
    default_code = "not_found"
    default_status = 404


class InvariantViolation(DomainError):
    default_code = "conflict"
    default_status = 409
