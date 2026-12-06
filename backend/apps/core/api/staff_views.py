"""Settings → Permissions: the people, their role and their own overrides (spec 03-roles)."""

from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api import serializers as s
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.models import Role
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P, RoleCode
from apps.core.services import staff as service


def staff_out(user) -> dict:
    from apps.billing.models import DoctorBilling

    billing = DoctorBilling.objects.filter(doctor=user).select_related("grade").first()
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
        "must_change_password": user.must_change_password,
        "grade": billing.grade.code if billing else "",
        "grade_name": billing.grade.name_ar if billing else "",
    }


class StaffRoleOptionsView(GenericAPIView):
    """The roles this person may hand out, by name only.

    staff.manage needs a role to add somebody, and the role list itself is roles.manage: the
    permission sets behind those names stay with the owner. The owner role is never offered -
    there is one owner, and create_staff refuses a second.
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.STAFF_MANAGE}

    def get(self, request):
        rows = (
            Role.objects.filter(is_deleted=False)
            .exclude(code=RoleCode.OWNER)
            .order_by("-is_system", "code")
        )
        return Response(
            [
                {
                    "id": role.pk,
                    "code": role.code,
                    "name_ar": role.name_ar,
                    "name_en": role.name_en,
                    "all_branches": role.all_branches,
                }
                for role in rows
            ]
        )


class StaffListView(GenericAPIView):
    """Everyone this person may manage, and adding a new person."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.STAFF_MANAGE, "POST": P.STAFF_MANAGE}
    serializer_class = s.StaffCreateSerializer

    def get(self, request):
        return Response([staff_out(person) for person in service.staff_list(request.user)])

    def post(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        person = service.create_staff(
            user=request.user,
            employee_id=data.validated_data["employee_id"],
            username=data.validated_data.get("username", ""),
            full_name=data.validated_data["full_name"],
            role_id=data.validated_data["role_id"],
            branch_ids=data.validated_data.get("branch_ids") or [],
            password=data.validated_data["password"],
            email=data.validated_data.get("email", ""),
            grade_code=data.validated_data.get("grade", ""),
            ip=client_ip(request),
        )
        return Response(staff_out(person), status=201)


class StaffDetailView(GenericAPIView):
    """One person: read the row, or set their branches and grade.

    staff.manage reaches this; the role field inside it stays the owner's (see service.assign).
    """

    permission_classes = [RolePermission]
    # Read with either power; the patch splits inside the service (role vs branch and grade).
    permission_map = {
        "GET": (P.STAFF_MANAGE, P.ROLES_MANAGE),
        "PATCH": (P.STAFF_MANAGE, P.ROLES_MANAGE),
    }
    serializer_class = s.StaffUpdateSerializer

    def get(self, request, pk):
        staff = service.staff_by_id(request.user, pk)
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
        staff = service.staff_by_id(request.user, pk)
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


class StaffPasswordResetView(GenericAPIView):
    """Hand someone a temporary password. They must replace it at the next sign-in.

    The owner may reset anyone but the owner; a manager or HR only someone in their own branches.
    """

    permission_classes = [RolePermission]
    permission_map = {"POST": P.STAFF_MANAGE}
    serializer_class = s.PasswordResetSerializer

    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        person = service.reset_password(
            user=request.user,
            staff_id=pk,
            password=data.validated_data["password"],
            ip=client_ip(request),
        )
        return Response(staff_out(person))
