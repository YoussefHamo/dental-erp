"""Settings → Permissions: the people, their role and their own overrides (spec 03-roles)."""

from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api import serializers as s
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.core.services import staff as service


def staff_out(user) -> dict:
    return {
        "id": user.pk,
        "employee_id": user.employee_id,
        "full_name": user.full_name,
        "role": {
            "id": user.role_id,
            "code": user.role.code,
            "name_ar": user.role.name_ar,
            "name_en": user.role.name_en,
        },
        "branches": [
            {"id": branch.pk, "code": branch.code, "name_ar": branch.name_ar}
            for branch in user.branches.all()
        ],
        "overrides": [
            {"codename": row.codename, "effect": row.effect}
            for row in user.permission_overrides.all()
        ],
        "permissions": sorted(user.permission_codes()),
    }


class StaffListView(GenericAPIView):
    """Everyone active, for the person picker on the Settings screen."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE}

    def get(self, request):
        return Response([staff_out(user) for user in service.staff_list()])


class StaffDetailView(GenericAPIView):
    """One person: read the row, or set their role and branches."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE, "PATCH": P.ROLES_MANAGE}
    serializer_class = s.StaffUpdateSerializer

    def get(self, request, pk):
        staff = service.staff_by_id(pk)
        if staff is None:
            raise NotFoundInBranch("Not found.")
        return Response(staff_out(staff))

    def patch(self, request, pk):
        d = s.StaffUpdateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        values = d.validated_data
        staff = service.assign(
            user=request.user,
            staff_id=pk,
            changes={k: v for k, v in values.items() if k != "reason"},
            reason=values.get("reason", ""),
            ip=client_ip(request),
        )
        return Response(staff_out(staff))


class StaffPermissionView(GenericAPIView):
    """One person's own overrides: read them, or replace the set."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE, "PATCH": P.ROLES_MANAGE}
    serializer_class = s.StaffPermissionSerializer

    def get(self, request, pk):
        staff = service.staff_by_id(pk)
        if staff is None:
            raise NotFoundInBranch("Not found.")
        return Response(staff_out(staff))

    def patch(self, request, pk):
        d = s.StaffPermissionSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        staff = service.set_overrides(
            user=request.user,
            staff_id=pk,
            overrides=d.validated_data["overrides"],
            ip=client_ip(request),
        )
        return Response(staff_out(staff))
