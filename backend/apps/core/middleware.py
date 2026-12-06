from __future__ import annotations

import time
import uuid

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.http import JsonResponse

# A temporary password buys exactly one thing: the chance to replace it. While the flag is set,
# these are the only endpoints that answer (spec 03-roles: the person who typed the password is
# not the person it belongs to, so it must not reach the ERP).
TEMP_PASSWORD_ALLOWED_PATHS = frozenset(
    {
        "/api/v1/auth/me/",  # the screen reads the name and the flag
        "/api/v1/auth/password/",  # the change itself
        "/api/v1/auth/logout/",  # and leaving
        "/api/v1/auth/token/logout/",
        "/api/v1/auth/csrf/",  # the cookie the change is posted with
    }
)


class TraceIdMiddleware:
    """Gives every request a trace id, echoed in X-Trace-Id and in every error body."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.trace_id = uuid.uuid4().hex
        response = self.get_response(request)
        response["X-Trace-Id"] = request.trace_id
        return response


class ApiNoStoreMiddleware:
    """No API answer is kept by the browser.

    A reception PC is shared and changes hands between shifts, and every screen in this app is
    somebody's medical or money record. Django and DRF set no caching header, so a browser is free
    to keep a patient's page in its disk cache and hand it to the next person who presses Back.
    `no-store` costs one more request per screen and keeps the record on the server, where the
    session is checked.

    Static files are not touched: nginx owns them and their long cache (SECURITY.md s11).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "no-store"
        return response


class AbsoluteSessionTimeoutMiddleware:
    """A session dies 7 days after login even if it is used every day (SECURITY.md s2)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = request.session
        if SESSION_KEY in session:
            started = session.get("login_at")
            age = settings.SESSION_ABSOLUTE_AGE_SECONDS
            if started is None or time.time() - started > age:
                session.flush()
        return self.get_response(request)


class MustChangePasswordMiddleware:
    """Refuses the whole API while `must_change_password` is set (SECURITY.md s2).

    The browser already sends the person to the password screen; that is the friendly path, not
    the enforcement. A temporary password is typed by someone else, so until it is replaced the
    session - cookie or bearer token - reaches nothing but the change itself.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = self._user(request)
        if (
            user is not None
            and getattr(user, "must_change_password", False)
            and request.path not in TEMP_PASSWORD_ALLOWED_PATHS
        ):
            self._audit(request, user)
            return JsonResponse(
                {
                    "error": {
                        "code": "must_change_password",
                        "message": "Replace the temporary password before using the system.",
                        "field_errors": {},
                        "trace_id": getattr(request, "trace_id", ""),
                    }
                },
                status=403,
            )
        return self.get_response(request)

    @staticmethod
    def _user(request):
        """Who is asking: the session, or the bearer token the mobile clients use."""
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return user
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.startswith("Bearer "):
            return None
        from rest_framework_simplejwt.authentication import JWTAuthentication

        try:
            result = JWTAuthentication().authenticate(request)
        except Exception:  # noqa: BLE001 - a bad token is DRF's to refuse, not a 500 here
            return None
        return result[0] if result else None

    @staticmethod
    def _audit(request, user) -> None:
        from apps.core.models import AuditAction
        from apps.core.services.audit import record_audit

        try:
            record_audit(
                action=AuditAction.PERMISSION_DENIED,
                actor=user,
                object_type="endpoint",
                object_id=request.path[:64],
                after={"method": request.method, "reason": "must_change_password"},
            )
        except Exception:  # noqa: BLE001, S110 - the refusal stands even if the log write fails
            pass
