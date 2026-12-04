from __future__ import annotations

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import Center


class HealthView(APIView):
    """Liveness plus a database round trip. Public on purpose: container health checks and
    uptime monitors have no session. Returns no business data."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        Center.all_objects.exists()  # ORM query: fails loudly when the database is down
        return Response({"status": "ok", "database": "ok"})
