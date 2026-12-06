"""One handler maps every error to the API error shape (ARCHITECTURE.md s6)."""

from __future__ import annotations

import logging

from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions as drf
from rest_framework.response import Response

from apps.core.errors import DomainError

logger = logging.getLogger("apps.core.errors")


def _body(
    request, code: str, message: str, field_errors: dict | None = None, details: dict | None = None
) -> dict:
    body = {
        "error": {
            "code": code,
            "message": message,
            "field_errors": field_errors or {},
            "trace_id": getattr(request, "trace_id", ""),
        }
    }
    if details:
        body["error"]["details"] = details  # structured extras, e.g. the duplicate matches
    return body


def _flatten(detail) -> dict[str, list[str]]:
    if isinstance(detail, dict):
        return {
            str(k): [str(i) for i in (v if isinstance(v, list) else [v])] for k, v in detail.items()
        }
    return {
        "non_field_errors": [str(i) for i in (detail if isinstance(detail, list) else [detail])]
    }


def api_exception_handler(exc, context):
    request = context.get("request")
    drf_request = request
    http_request = getattr(request, "_request", request)

    if isinstance(exc, DomainError):
        if exc.status_code == 403:  # role-level and domain-level refusals are both security events
            _audit_denial(drf_request, http_request)
        return Response(
            _body(http_request, exc.code, exc.message, exc.field_errors, exc.details),
            status=exc.status_code,
        )
    if isinstance(exc, ObjectDoesNotExist):  # a row vanished under us (delete racing a write)
        return Response(_body(http_request, "not_found", "Not found."), status=404)
    if isinstance(exc, drf.ValidationError):
        return Response(
            _body(http_request, "validation_error", "Invalid input.", _flatten(exc.detail)),
            status=400,
        )
    if isinstance(exc, drf.Throttled):
        # Arabic and actionable: the person reading it is at the desk, not a developer.
        response = Response(
            _body(
                http_request,
                "rate_limited",
                "محاولات كتير في وقت قصير. استنى دقيقة وجرّب تاني.",
            ),
            status=429,
        )
        if exc.wait is not None:
            response["Retry-After"] = str(int(exc.wait))
        return response
    if isinstance(exc, (drf.NotAuthenticated, drf.AuthenticationFailed)):
        return Response(_body(http_request, "not_authenticated", "Sign in required."), status=401)
    if isinstance(exc, (drf.PermissionDenied, DjangoPermissionDenied)):
        _audit_denial(drf_request, http_request)
        return Response(_body(http_request, "permission_denied", "Not allowed."), status=403)
    if isinstance(exc, (drf.NotFound, Http404)):
        return Response(_body(http_request, "not_found", "Not found."), status=404)
    if isinstance(exc, drf.APIException):
        return Response(
            _body(http_request, "request_error", "Request failed."), status=exc.status_code
        )

    logger.exception("unhandled error trace_id=%s", getattr(http_request, "trace_id", ""))
    return Response(_body(http_request, "server_error", "Unexpected error."), status=500)


def _audit_denial(drf_request, http_request) -> None:
    """Permission denials are security events (SECURITY.md s8)."""
    from apps.core.models import AuditAction
    from apps.core.services.audit import record_audit

    user = getattr(drf_request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return
    record_audit(
        action=AuditAction.PERMISSION_DENIED,
        actor=user,
        object_type="endpoint",
        object_id=http_request.path[:64],
        after={"method": http_request.method},
        ip=client_ip(drf_request),
    )


def client_ip(request) -> str | None:
    from apps.core.net import client_address

    return client_address(request)
