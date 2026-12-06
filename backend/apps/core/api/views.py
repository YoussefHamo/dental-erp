from __future__ import annotations

import time

from django.contrib.auth import login, logout, update_session_auth_hash
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.middleware.csrf import CsrfViewMiddleware
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from apps.core.api.base import StrictSerializer
from apps.core.api.exception_handler import client_ip
from apps.core.api.serializers import (
    LoginInSerializer,
    MeOutSerializer,
    PasswordChangeSerializer,
)
from apps.core.errors import InvalidCredentials, NotFoundInBranch
from apps.core.models import Center
from apps.core.services import auth as auth_service
from apps.core.services import staff as staff_service
from apps.core.services import tokens as token_service
from apps.core.throttling import AuthRateThrottle

BACKEND = "django.contrib.auth.backends.ModelBackend"


def _enforce_csrf(request) -> None:
    """Login is a session write by an anonymous caller, so SessionAuthentication's own CSRF
    check never runs. Run it here to block login CSRF."""
    check = CsrfViewMiddleware(lambda r: None)
    check.process_request(request._request)
    if check.process_view(request._request, None, (), {}) is not None:
        raise PermissionDenied("CSRF check failed.")


class HealthView(APIView):
    """Liveness plus a database round trip. Public on purpose: container health checks and
    uptime monitors have no session. Returns no business data."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        Center.all_objects.exists()  # ORM query: fails loudly when the database is down
        return Response({"status": "ok", "database": "ok"})


class CsrfView(APIView):
    """Sets the CSRF cookie the SPA echoes back in X-CSRFToken. Public: it carries no data."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @classmethod
    def as_view(cls, **initkwargs):
        return ensure_csrf_cookie(super().as_view(**initkwargs))

    def get(self, request):
        return Response({"detail": "ok"})


class LoginView(APIView):
    """Session login for the web app."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        _enforce_csrf(request)
        data = LoginInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user, _ = auth_service.authenticate_credentials(
            identifier=data.validated_data["identifier"],
            password=data.validated_data["password"],
            ip=client_ip(request),
        )
        login(request._request, user, backend=BACKEND)  # rotates the session id
        request._request.session["login_at"] = time.time()
        return Response(MeOutSerializer(user).data)


class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        auth_service.record_logout(user=request.user, ip=client_ip(request))
        logout(request._request)  # invalidates the session server-side
        return Response(status=204)


class PasswordChangeView(APIView):
    """The person changes their own password. The current one has to be known first."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = PasswordChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = staff_service.change_own_password(
            user=request.user,
            current_password=data.validated_data["current_password"],
            new_password=data.validated_data["new_password"],
            ip=client_ip(request),
        )
        update_session_auth_hash(request._request, user)  # keep this session signed in
        return Response(MeOutSerializer(user).data)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeOutSerializer(request.user).data)


class TokenView(APIView):
    """Token login for the future mobile apps. Bearer tokens only: no cookies, so no CSRF."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        data = LoginInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tokens = token_service.issue_token_pair(
            identifier=data.validated_data["identifier"],
            password=data.validated_data["password"],
            ip=client_ip(request),
        )
        return Response(tokens)


class RefreshInSerializer(StrictSerializer):
    refresh = serializers.CharField(max_length=4096)


class TokenRefreshView(APIView):
    """Exchange a refresh token. Refused for a deactivated or locked account and after the
    session's absolute lifetime. Rotation and blacklisting follow simplejwt's serializer."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        data = RefreshInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        token_service.check_refresh_allowed(data.validated_data["refresh"])
        serializer = TokenRefreshSerializer(data={"refresh": data.validated_data["refresh"]})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError:
            raise InvalidCredentials("Invalid token.") from None
        return Response(serializer.validated_data)


class TokenLogoutView(APIView):
    """Mobile logout: blacklist the refresh token. Possession of it is the credential."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        data = RefreshInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        token_service.revoke_refresh_token(
            refresh_value=data.validated_data["refresh"], ip=client_ip(request)
        )
        return Response(status=204)


NOTIFICATION_PAGE = 50


class NotificationListView(APIView):
    """The caller's own notices, newest first, with the unread count for the rail badge.

    Paged by keyset on (created_at, pk) - the model's own ordering - so a page never shifts under
    the reader when a notice arrives: `?cursor=` is the last row of the page before, and the
    answer carries `next_cursor` (null on the last page)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = request.user.notifications.select_related("branch")
        cursor = (request.query_params.get("cursor") or "").strip()
        if cursor:
            last = request.user.notifications.filter(pk=_cursor_pk(cursor)).first()
            if last is not None:
                rows = rows.filter(
                    Q(created_at__lt=last.created_at)
                    | Q(created_at=last.created_at, pk__lt=last.pk)
                )
        page = list(rows[: NOTIFICATION_PAGE + 1])
        more = len(page) > NOTIFICATION_PAGE
        page = page[:NOTIFICATION_PAGE]
        return Response(
            {
                "unread": request.user.notifications.filter(read_at__isnull=True).count(),
                "next_cursor": str(page[-1].pk) if more and page else None,
                "results": [
                    {
                        "id": row.pk,
                        "kind": row.kind,
                        "title_ar": row.title_ar,
                        "body_ar": row.body_ar,
                        "object_type": row.object_type,
                        "object_id": row.object_id,
                        "created_at": row.created_at.isoformat(),
                        "read": row.read_at is not None,
                    }
                    for row in page
                ],
            }
        )


def _cursor_pk(cursor: str) -> int:
    """The cursor is a notification id. Anything else is the first page, never a 500."""
    try:
        return int(cursor)
    except ValueError:
        return 0


class NotificationReadAllView(APIView):
    """One UPDATE for every unread notice of the caller: the bell's "mark all read".

    Scoped like the list - the caller's own rows, nothing else - and idempotent: a second click
    marks 0 and is a 200. A per-row loop would be 50 writes from one click."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        marked = request.user.notifications.filter(read_at__isnull=True).update(
            read_at=timezone.now(), updated_at=timezone.now()
        )
        return Response({"marked": marked})


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        row = request.user.notifications.filter(pk=pk).first()
        if row is None:
            # Someone else's notification is not found here, never acknowledged (404).
            raise NotFoundInBranch("Not found.")
        if row.read_at is None:
            row.read_at = timezone.now()
            row.save(update_fields=["read_at", "updated_at"])
        return Response({"ok": True})
