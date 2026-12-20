"""Health and session auth views."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import login, logout
from django.db import DatabaseError
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.serializers import LoginInSerializer, MeOutSerializer
from apps.core.models import AuditAction, Branch
from apps.core.services.audit import record_audit
from apps.core.services.auth import authenticate_user
from apps.core.throttling import AnonThrottle, AuthThrottle


def _client_ip(request) -> str | None:
    num_proxies = int(getattr(settings, "REST_FRAMEWORK", {}).get("NUM_PROXIES", 0))
    if num_proxies > 0:
        xff = request.META.get("HTTP_X_FORWARDED_FOR")
        if xff:
            parts = [part.strip() for part in xff.split(",") if part.strip()]
            if parts:
                return parts[-num_proxies] if len(parts) >= num_proxies else parts[0]
    return request.META.get("REMOTE_ADDR") or None


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [AnonThrottle]

    def get(self, request):
        try:
            Branch.objects.exists()
        except DatabaseError:
            return Response({"status": "error", "database": "unavailable"}, status=503)
        return Response({"status": "ok", "database": "ok"})


class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [AnonThrottle]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [AuthThrottle]

    def post(self, request):
        ser = LoginInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = authenticate_user(
            identifier=ser.validated_data["identifier"],
            password=ser.validated_data["password"],
            ip_address=_client_ip(request),
            trace_id=getattr(request, "trace_id", ""),
        )
        login(request, user)
        return Response(MeOutSerializer.from_user(user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        record_audit(
            actor=request.user,
            action=AuditAction.LOGOUT,
            resource_type="auth",
            resource_id=request.user.pk,
            summary="تسجيل خروج",
            trace_id=getattr(request, "trace_id", ""),
            ip_address=_client_ip(request),
        )
        logout(request)
        return Response({"status": "ok"})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeOutSerializer.from_user(request.user))
