"""Authentication service with per-account lockout and audit logging."""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

from apps.core.errors import DomainError
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit


def _lock_key(identifier: str) -> str:
    return f"auth:fail:{identifier.strip().lower()}"


def authenticate_user(
    *,
    identifier: str,
    password: str,
    ip_address: str | None = None,
    trace_id: str = "",
) -> User:
    ident = identifier.strip()
    if not ident or not password:
        raise DomainError(
            "بيانات الدخول غير صحيحة",
            code="invalid_credentials",
            status_code=401,
        )

    max_fails = int(getattr(settings, "LOGIN_MAX_FAILED_ATTEMPTS", 5))
    lock_seconds = int(getattr(settings, "LOGIN_LOCKOUT_MINUTES", 15)) * 60
    key = _lock_key(ident)
    fails = int(cache.get(key) or 0)
    if fails >= max_fails:
        record_audit(
            actor=None,
            action=AuditAction.LOGIN_FAILURE,
            resource_type="auth",
            summary="محاولة دخول أثناء قفل الحساب",
            trace_id=trace_id,
            ip_address=ip_address,
        )
        raise DomainError(
            "تم قفل الحساب مؤقتاً بسبب محاولات خاطئة متكررة. حاول بعد قليل.",
            code="account_locked",
            status_code=429,
        )

    user = (
        User.objects.filter(is_active=True)
        .filter(Q(employee_id__iexact=ident) | Q(username__iexact=ident))
        .first()
    )
    if user is None or not user.check_password(password):
        cache.set(key, fails + 1, timeout=lock_seconds)
        record_audit(
            actor=user,
            action=AuditAction.LOGIN_FAILURE,
            resource_type="auth",
            resource_id=user.pk if user else "",
            summary="بيانات دخول غير صحيحة",
            trace_id=trace_id,
            ip_address=ip_address,
        )
        raise DomainError(
            "بيانات الدخول غير صحيحة",
            code="invalid_credentials",
            status_code=401,
        )

    cache.delete(key)
    record_audit(
        actor=user,
        action=AuditAction.LOGIN_SUCCESS,
        resource_type="auth",
        resource_id=user.pk,
        summary="تسجيل دخول ناجح",
        trace_id=trace_id,
        ip_address=ip_address,
    )
    return user
