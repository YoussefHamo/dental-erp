from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api.base import DefaultPagination
from apps.core.api.exception_handler import client_ip
from apps.core.permissions import BranchScopedPermission, RolePermission
from apps.core.permissions_registry import P
from apps.core.throttling import SearchThrottle
from apps.insurance.api.serializers import percent_to_bp
from apps.patients import selectors
from apps.patients.api.serializers import (
    PatientCreateSerializer,
    PatientDeleteSerializer,
    PatientUpdateSerializer,
    patient_out,
    patient_row,
)
from apps.patients.services import patients as service

SEARCH_PAGE_SIZE = 20


class PatientSearchPagination(DefaultPagination):
    """A search answer is a short page. No total count, and the page size is not the caller's."""

    page_size = SEARCH_PAGE_SIZE
    page_size_query_param = None
    max_page_size = None


class PatientListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.PATIENTS_READ, "POST": P.PATIENTS_WRITE}
    pagination_class = DefaultPagination
    serializer_class = PatientCreateSerializer

    def get_throttles(self):
        """A search is typing, not a click: it gets its own scope. Listing without a text keeps
        the ordinary one, so nothing else on this endpoint moved."""
        if self.request.query_params.get("q", "").strip():
            return [SearchThrottle()]
        return super().get_throttles()

    def get(self, request):
        q = request.query_params.get("q", "").strip()[:80]
        self.pagination_class = PatientSearchPagination if q else DefaultPagination
        page = self.paginate_queryset(selectors.search_patients(request.user, q))
        response = self.get_paginated_response([patient_row(p) for p in page])
        response.data["other_branches"] = selectors.other_branch_hint(request.user, q)
        return response

    def post(self, request):
        data = PatientCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        branch = None
        if values.get("branch") is not None:
            branch = selectors.branch_by_id(values["branch"])
            if branch is None:
                from apps.core.errors import PermissionDeniedForRole

                raise PermissionDeniedForRole(
                    "No access to that branch.", code="branch_not_allowed"
                )
        values.pop("branch", None)
        family = None
        if values.get("family_of") is not None:
            family = service.get_patient_for_user(request.user, values["family_of"])
        values.pop("family_of", None)
        confirmed = values.pop("shared_phone_confirmed", False)
        if "company" in values:
            values["company_id"] = values.pop("company")
        if values.get("coverage_percent") is not None:
            values["coverage_percent_bp"] = percent_to_bp(values.pop("coverage_percent"))
        else:
            values.pop("coverage_percent", None)
        patient = service.create_patient(
            user=request.user,
            data=values,
            branch=branch,
            family_of=family,
            shared_phone_confirmed=confirmed,
            ip=client_ip(request),
        )
        return Response(patient_out(patient, request.user), status=201)


class PatientDetailView(GenericAPIView):
    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {
        "GET": P.PATIENTS_READ,
        "PATCH": P.PATIENTS_WRITE,
        "DELETE": P.PATIENTS_DELETE,
    }
    serializer_class = PatientUpdateSerializer

    def get_object(self):
        patient = service.get_patient_for_user(self.request.user, self.kwargs["pk"])
        self.check_object_permissions(self.request, patient)
        return patient

    def get(self, request, pk):
        return Response(patient_out(self.get_object(), request.user))

    def patch(self, request, pk):
        patient = self.get_object()
        data = PatientUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        confirmed = changes.pop("shared_phone_confirmed", False)
        reason = changes.pop("payer_change_reason", "")
        if "company" in changes:
            changes["company_id"] = changes.pop("company")
        if changes.get("coverage_percent") is not None:
            changes["coverage_percent_bp"] = percent_to_bp(changes.pop("coverage_percent"))
        else:
            changes.pop("coverage_percent", None)
        patient = service.update_patient(
            user=request.user,
            patient=patient,
            changes=changes,
            shared_phone_confirmed=confirmed,
            payer_change_reason=reason,
            ip=client_ip(request),
        )
        return Response(patient_out(patient, request.user))

    def delete(self, request, pk):
        patient = self.get_object()
        data = PatientDeleteSerializer(data=request.data or {})
        data.is_valid(raise_exception=True)
        service.delete_patient(
            user=request.user,
            patient=patient,
            reason=data.validated_data.get("reason", ""),
            ip=client_ip(request),
        )
        return Response(status=204)
