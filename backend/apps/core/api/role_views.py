"""Settings → Permissions: the roles the owner edits, and the permission catalogue."""

from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api import serializers as s
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.models import Role
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P, catalogue
from apps.core.services import roles as service


def role_out(role: Role) -> dict:
    return {
        "id": role.pk,
        "code": role.code,
        "name_ar": role.name_ar,
        "name_en": role.name_en,
        "all_branches": role.all_branches,
        "is_system": role.is_system,
        "permissions": sorted(role.permissions.values_list("codename", flat=True)),
        "users_count": role.users.count(),
    }


class RoleListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE, "POST": P.ROLES_MANAGE}
    serializer_class = s.RoleCreateSerializer

    def get(self, request):
        rows = (
            Role.objects.filter(is_deleted=False)
            .prefetch_related("permissions")
            .order_by("-is_system", "code")
        )
        return Response([role_out(r) for r in rows])

    def post(self, request):
        d = s.RoleCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        values = d.validated_data
        role = service.create_role(
            user=request.user,
            code=values["code"],
            name_ar=values["name_ar"],
            name_en=values["name_en"],
            permissions=values.get("permissions", []),
            all_branches=values.get("all_branches", False),
            ip=client_ip(request),
        )
        return Response(role_out(role), status=201)


class RoleDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE, "PATCH": P.ROLES_MANAGE, "DELETE": P.ROLES_MANAGE}
    serializer_class = s.RoleUpdateSerializer

    def get(self, request, pk):
        role = Role.objects.filter(pk=pk, is_deleted=False).first()
        if role is None:
            raise NotFoundInBranch("Not found.")
        return Response(role_out(role))

    def patch(self, request, pk):
        d = s.RoleUpdateSerializer(data=request.data, partial=True)
        d.is_valid(raise_exception=True)
        role = service.update_role(
            user=request.user, role_id=pk, changes=d.validated_data, ip=client_ip(request)
        )
        return Response(role_out(role))

    def delete(self, request, pk):
        service.delete_role(user=request.user, role_id=pk, ip=client_ip(request))
        return Response(status=204)


class PermissionCatalogueView(GenericAPIView):
    """The permissions, grouped by module, so the screen is data-driven."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.ROLES_MANAGE}

    def get(self, request):
        return Response({"modules": catalogue()})
