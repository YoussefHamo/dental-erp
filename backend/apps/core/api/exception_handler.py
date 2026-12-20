"""Unified API error envelope: {error: {code, message, field_errors, trace_id}}."""

from __future__ import annotations

import logging

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.core.errors import DomainError

logger = logging.getLogger(__name__)


def _envelope(
    *,
    code: str,
    message: str,
    status_code: int,
    trace_id: str,
    field_errors: dict[str, list[str]] | None = None,
) -> Response:
    return Response(
        {
            "error": {
                "code": code,
                "message": message,
                "field_errors": field_errors or {},
                "trace_id": trace_id,
            }
        },
        status=status_code,
    )


def _flatten_field_errors(detail) -> dict[str, list[str]]:
    if isinstance(detail, dict):
        return {
            str(k): [str(item) for item in (v if isinstance(v, list) else [v])]
            for k, v in detail.items()
        }
    if isinstance(detail, list):
        return {"non_field_errors": [str(item) for item in detail]}
    return {}


def api_exception_handler(exc, context):
    request = context.get("request")
    trace_id = getattr(request, "trace_id", "") if request is not None else ""

    if isinstance(exc, DomainError):
        return _envelope(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            trace_id=trace_id,
            field_errors=exc.field_errors,
        )

    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled API exception (trace_id=%s)", trace_id)
        return _envelope(
            code="internal_error",
            message="حدث خطأ غير متوقع. أعد المحاولة أو تواصل مع الدعم.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            trace_id=trace_id,
        )

    if isinstance(exc, exceptions.ValidationError):
        return _envelope(
            code="validation_error",
            message="يرجى مراجعة البيانات المدخلة",
            status_code=response.status_code,
            trace_id=trace_id,
            field_errors=_flatten_field_errors(exc.detail),
        )
    if isinstance(exc, exceptions.NotAuthenticated | exceptions.AuthenticationFailed):
        return _envelope(
            code="not_authenticated",
            message="يرجى تسجيل الدخول أولاً",
            status_code=status.HTTP_401_UNAUTHORIZED,
            trace_id=trace_id,
        )
    if isinstance(exc, exceptions.PermissionDenied):
        return _envelope(
            code="permission_denied",
            message=str(exc.detail) or "ليست لديك صلاحية لتنفيذ هذا الإجراء",
            status_code=status.HTTP_403_FORBIDDEN,
            trace_id=trace_id,
        )
    if isinstance(exc, exceptions.NotFound):
        return _envelope(
            code="not_found",
            message="العنصر غير موجود",
            status_code=status.HTTP_404_NOT_FOUND,
            trace_id=trace_id,
        )
    if isinstance(exc, exceptions.Throttled):
        return _envelope(
            code="throttled",
            message="تم تجاوز الحد المسموح للطلبات، حاول لاحقاً",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            trace_id=trace_id,
        )

    return _envelope(
        code="api_error",
        message=str(response.data.get("detail", "تعذر تنفيذ الطلب"))
        if isinstance(response.data, dict)
        else "تعذر تنفيذ الطلب",
        status_code=response.status_code,
        trace_id=trace_id,
    )
