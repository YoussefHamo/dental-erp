"""Patient search and quick-create API views."""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.params import parse_positive_int
from apps.core.permissions import require_permission
from apps.core.permissions_registry import P
from apps.core.throttling import SearchThrottle
from apps.patients.api.serializers import PatientCreateSerializer, PatientOutSerializer
from apps.patients.selectors import search_patients
from apps.patients.services.patients import create_patient


class PatientListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [require_permission(P.PATIENTS_CREATE)()]
        return [require_permission(P.PATIENTS_VIEW)()]

    def get_throttles(self):
        if self.request.method == "GET":
            return [SearchThrottle()]
        return super().get_throttles()

    def get(self, request):
        branch_id = parse_positive_int(request.query_params.get("branch"), "branch", required=True)
        assert branch_id is not None
        limit = parse_positive_int(request.query_params.get("limit"), "limit") or 20
        patients = search_patients(
            user=request.user,
            branch_id=branch_id,
            query=request.query_params.get("q", ""),
            limit=limit,
        )
        return Response({"results": PatientOutSerializer(patients, many=True).data, "next": None})

    def post(self, request):
        ser = PatientCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        patient = create_patient(
            user=request.user,
            branch_id=ser.validated_data["branch"],
            full_name=ser.validated_data["full_name"],
            phone=ser.validated_data["phone"],
            allow_duplicate_phone=ser.validated_data["allow_duplicate_phone"],
            notes=ser.validated_data["notes"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(PatientOutSerializer(patient).data, status=status.HTTP_201_CREATED)
