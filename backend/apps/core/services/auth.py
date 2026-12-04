"""Credential checks with lockout and audit (SECURITY.md s2, s3, s8)."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.errors import AccountLocked, InvalidCredentials
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit

_DUMMY_HASH: str | None = None


def _burn_hash_time(password: str) -> None:
    """Spend the same time on an unknown login as on a known one."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = make_password("not-a-real-password")
    check_password(password, _DUMMY_HASH)


def _find_user(identifier: str) -> User | None:
    identifier = identifier.strip()
    if not identifier:
        return None
    return (
        User.objects.select_related("role")
        .filter(Q(employee_id__iexact=identifier) | Q(email__iexact=identifier) & ~Q(email=""))
        .first()
    )


def authenticate_credentials(*, identifier: str, password: str, ip: str | None) -> User:
    """Return the user or raise. Unknown user and wrong password look the same to the caller.

    The identifier is stored in the audit row only when it matched a real account, so a
    password typed into the wrong box never lands in the log.
    """
    user = _find_user(identifier)

    if user is not None and user.is_locked():
        record_audit(
            action=AuditAction.LOGIN_FAILURE,
            actor=user,
            object_type="user",
            object_id=user.pk,
            reason="account_locked",
            ip=ip,
        )
        raise AccountLocked("Account is locked. Try again later.")

    if user is None or not user.is_active:
        _burn_hash_time(password)
        record_audit(action=AuditAction.LOGIN_FAILURE, reason="unknown_or_inactive", ip=ip)
        raise InvalidCredentials("Invalid credentials.")

    if not user.check_password(password):
        _register_failure(user, ip)
        raise InvalidCredentials("Invalid credentials.")

    with transaction.atomic():
        User.objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None)
        record_audit(
            action=AuditAction.LOGIN_SUCCESS,
            actor=user,
            object_type="user",
            object_id=user.pk,
            ip=ip,
        )
    return user


@transaction.atomic
def _register_failure(user: User, ip: str | None) -> None:
    locked = User.objects.select_for_update().get(pk=user.pk)
    locked.failed_login_count += 1
    record_audit(
        action=AuditAction.LOGIN_FAILURE,
        actor=locked,
        object_type="user",
        object_id=locked.pk,
        reason="bad_password",
        ip=ip,
    )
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


def record_token_issued(*, user: User, ip: str | None) -> None:
    record_audit(
        action=AuditAction.TOKEN_ISSUED, actor=user, object_type="user", object_id=user.pk, ip=ip
    )
