from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api.base import DefaultPagination
from apps.core.api.exception_handler import client_ip
from apps.core.api.serializers import (
    BranchCreateInSerializer,
    BranchOutSerializer,
    BranchUpdateInSerializer,
)
from apps.core.permissions import BranchScopedPermission, RolePermission
from apps.core.permissions_registry import P
from apps.core.selectors import branches_for_user
from apps.core.services import branches as branch_service


class BranchPagination(DefaultPagination):
    ordering = "code"


class BranchListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.BRANCHES_READ, "POST": P.BRANCHES_MANAGE}
    pagination_class = BranchPagination
    serializer_class = BranchOutSerializer

    def get_queryset(self):
        return branches_for_user(self.request.user)

    def get(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(BranchOutSerializer(page, many=True).data)

    def post(self, request):
        data = BranchCreateInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        branch = branch_service.create_branch(
            user=request.user, ip=client_ip(request), **data.validated_data
        )
        return Response(BranchOutSerializer(branch).data, status=201)


class BranchDetailView(GenericAPIView):
    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"GET": P.BRANCHES_READ, "PATCH": P.BRANCHES_MANAGE}
    branch_attr = "id"  # for a Branch the object is its own scope
    serializer_class = BranchOutSerializer

    def get_queryset(self):
        return branches_for_user(self.request.user)

    def get_object(self):
        branch = get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
        self.check_object_permissions(self.request, branch)
        return branch

    def get(self, request, pk):
        return Response(BranchOutSerializer(self.get_object()).data)

    def patch(self, request, pk):
        branch = self.get_object()
        data = BranchUpdateInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        reason = changes.pop("reason", "")
        branch = branch_service.update_branch(
            user=request.user, branch=branch, changes=changes, ip=client_ip(request), reason=reason
        )
        return Response(BranchOutSerializer(branch).data)
