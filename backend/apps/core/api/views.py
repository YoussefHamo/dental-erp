from __future__ import annotations

import time

from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.api.exception_handler import client_ip
from apps.core.api.serializers import LoginInSerializer, MeOutSerializer
from apps.core.models import Center
from apps.core.services import auth as auth_service

BACKEND = "django.contrib.auth.backends.ModelBackend"


class AuthRateThrottle(AnonRateThrottle):
    """Login and token endpoints: 10 requests a minute per IP (SECURITY.md s3)."""

    scope = "auth"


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
        user = auth_service.authenticate_credentials(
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
        ip = client_ip(request)
        user = auth_service.authenticate_credentials(
            identifier=data.validated_data["identifier"],
            password=data.validated_data["password"],
            ip=ip,
        )
        auth_service.record_token_issued(user=user, ip=ip)
        refresh = RefreshToken.for_user(user)
        return Response({"access": str(refresh.access_token), "refresh": str(refresh)})
