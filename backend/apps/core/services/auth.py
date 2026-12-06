"""Credential checks with lockout and audit (SECURITY.md s2, s3, s8)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import timedelta
from typing import TypeVar

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import Throttled

from apps.core.errors import InvalidCredentials
from apps.core.models import AuditAction, LoginFailureWindow, User
from apps.core.services.audit import record_audit

T = TypeVar("T")
_DUMMY_HASH: str | None = None


def _burn_hash_time(password: str) -> None:
    """Spend the same time on an unknown login as on a known one."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = make_password("not-a-real-password")
    check_password(password, _DUMMY_HASH)


def _find_user(identifier: str) -> User | None:
    """Match free-text usernames and legacy identifiers, refusing any ambiguous match."""
    identifier = identifier.strip()
    if not identifier:
        return None
    matches = list(
        User.objects.select_related("role").filter(
            Q(username__iexact=identifier)
            | Q(employee_id__iexact=identifier)
            | (Q(email__iexact=identifier) & ~Q(email=""))
        )[:2]
    )
    return matches[0] if len(matches) == 1 else None


WINDOW = timedelta(hours=1)


def _ip_key(ip: str | None) -> str:
    return hashlib.sha256((ip or "unknown").encode()).hexdigest()[:40]


def _ip_budget_spent(ip: str | None) -> bool:
    """True when this address has used its failures inside the current fixed window."""
    cutoff = timezone.now() - WINDOW
    count = (
        LoginFailureWindow.objects.filter(key=_ip_key(ip), window_start__gt=cutoff)
        .values_list("count", flat=True)
        .first()
    )
    return (count or 0) >= settings.LOGIN_MAX_FAILURES_PER_IP_PER_HOUR


def _count_ip_failure(ip: str | None) -> None:
    """Count one failure: 20 per address per fixed hour (SECURITY.md s3).

    The window starts at the first failure and does not slide. Each step is one atomic UPDATE (or
    an INSERT guarded by the unique key), so concurrent workers cannot lose a count."""
    key, now = _ip_key(ip), timezone.now()
    cutoff = now - WINDOW
    rows = LoginFailureWindow.objects
    if rows.filter(key=key, window_start__gt=cutoff).update(count=F("count") + 1):
        return
    if rows.filter(key=key, window_start__lte=cutoff).update(count=1, window_start=now):
        return
    try:
        with transaction.atomic():
            rows.create(key=key, window_start=now, count=1)
    except IntegrityError:  # another worker created it first: just count
        rows.filter(key=key).update(count=F("count") + 1)
    rows.filter(window_start__lt=now - 2 * WINDOW).delete()  # keep the table small


def authenticate_credentials(
    *,
    identifier: str,
    password: str,
    ip: str | None,
    success_action: str = AuditAction.LOGIN_SUCCESS,
    on_success: Callable[[User], T] | None = None,
) -> tuple[User, T | None]:
    """Return (user, on_success result) or raise InvalidCredentials / Throttled.

    Every refusal is the same 401 to the caller: unknown account, inactive account, wrong
    password and a locked account are indistinguishable (no account enumeration). The audit log
    keeps the real reason. The lockout check, the password check, the counter update, the success
    audit and `on_success` (token issue) all run in one transaction under a row lock, so two
    concurrent attempts cannot race a lock away and the audit row commits with the credential
    check.

    The identifier is stored in the audit row only when it matched a real account, so a password
    typed into the wrong box never lands in the log.
    """
    if _ip_budget_spent(ip):
        record_audit(action=AuditAction.LOGIN_FAILURE, reason="ip_budget_spent", ip=ip)
        raise Throttled(wait=3600)

    candidate = _find_user(identifier)
    if candidate is None:
        _burn_hash_time(password)
        record_audit(action=AuditAction.LOGIN_FAILURE, reason="unknown_account", ip=ip)
        _count_ip_failure(ip)
        raise InvalidCredentials("Invalid credentials.")

    outcome: str
    result: T | None = None
    with transaction.atomic():
        user = User.objects.select_for_update().select_related("role").get(pk=candidate.pk)
        if not user.is_active:
            _burn_hash_time(password)
            outcome = "inactive"
            _audit_failure(user, ip, "inactive_account")
        elif user.is_locked():
            _burn_hash_time(password)
            outcome = "locked"
            _audit_failure(user, ip, "account_locked")
        elif not user.check_password(password):
            outcome = "bad_password"
            _register_failure(user, ip)
        else:
            outcome = "ok"
            user.failed_login_count = 0
            user.locked_until = None
            user.save(update_fields=["failed_login_count", "locked_until"])
            record_audit(
                action=success_action,
                actor=user,
                object_type="user",
                object_id=user.pk,
                ip=ip,
            )
            if on_success is not None:
                result = on_success(user)
    if outcome != "ok":
        _count_ip_failure(ip)
        raise InvalidCredentials("Invalid credentials.")
    return user, result


def _audit_failure(user: User, ip: str | None, reason: str) -> None:
    record_audit(
        action=AuditAction.LOGIN_FAILURE,
        actor=user,
        object_type="user",
        object_id=user.pk,
        reason=reason,
        ip=ip,
    )


def _register_failure(locked: User, ip: str | None) -> None:
    """Caller holds the row lock (select_for_update) inside a transaction."""
    locked.failed_login_count += 1
    _audit_failure(locked, ip, "bad_password")
    if locked.failed_login_count >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
        locked.locked_until = timezone.now() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        locked.failed_login_count = 0
        record_audit(
            action=AuditAction.LOGIN_LOCKOUT,
            actor=locked,
            object_type="user",
            object_id=locked.pk,
            ip=ip,
        )
    locked.save(update_fields=["failed_login_count", "locked_until"])


def record_logout(*, user: User, ip: str | None) -> None:
    record_audit(
        action=AuditAction.LOGOUT, actor=user, object_type="user", object_id=user.pk, ip=ip
    )
