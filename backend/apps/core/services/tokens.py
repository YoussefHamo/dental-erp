"""Mobile bearer tokens (SECURITY.md s2). Short access token, rotating refresh token with an
absolute lifetime, and server-side revocation through the simplejwt blacklist."""

from __future__ import annotations

import time

from django.conf import settings
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.errors import InvalidCredentials
from apps.core.models import AuditAction, User
from apps.core.services import auth as auth_service
from apps.core.services.audit import record_audit

# Claim carrying the time of the password login. Copied on every rotation, never reset.
SESSION_START_CLAIM = "session_start"


def _mint(user: User) -> dict[str, str]:
    refresh = RefreshToken.for_user(user)
    refresh[SESSION_START_CLAIM] = int(time.time())
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def issue_token_pair(*, identifier: str, password: str, ip: str | None) -> dict[str, str]:
    """Credential check, TOKEN_ISSUED audit and token creation commit or roll back together."""
    _user, tokens = auth_service.authenticate_credentials(
        identifier=identifier,
        password=password,
        ip=ip,
        success_action=AuditAction.TOKEN_ISSUED,
        on_success=_mint,
    )
    assert tokens is not None
    return tokens


def check_refresh_allowed(refresh_value: str) -> None:
    """Raise InvalidCredentials unless this refresh token may still be exchanged: the account
    must be active and unlocked, and the session must be inside its absolute lifetime."""
    try:
        token = RefreshToken(refresh_value)  # signature, expiry and blacklist checks
        user = User.objects.get(pk=token["user_id"])
    except (TokenError, User.DoesNotExist, KeyError):
        raise InvalidCredentials("Invalid token.") from None
    started = int(token.payload.get(SESSION_START_CLAIM, 0))
    if (
        not user.is_active
        or user.is_locked()
        or time.time() - started > settings.MOBILE_SESSION_ABSOLUTE_SECONDS
    ):
        raise InvalidCredentials("Invalid token.")


def revoke_refresh_token(*, refresh_value: str, ip: str | None) -> None:
    """Blacklist the token (logout). Unknown or already dead tokens are a quiet success."""
    try:
        token = RefreshToken(refresh_value)
        user = User.objects.get(pk=token["user_id"])
        token.blacklist()
    except (TokenError, User.DoesNotExist, KeyError):
        return
    record_audit(
        action=AuditAction.LOGOUT, actor=user, object_type="user", object_id=user.pk, ip=ip
    )
