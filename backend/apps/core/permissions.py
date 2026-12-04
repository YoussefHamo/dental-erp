"""DRF permission classes: role check, then branch check (SECURITY.md s4)."""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from apps.core.errors import NotFoundInBranch
from apps.core.selectors import allowed_branch_ids


class RolePermission(BasePermission):
    """The view declares `permission_map = {"GET": "<codename>", ...}`.

    A method missing from the map is denied: fail closed.
    """

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        required = getattr(view, "permission_map", {}).get(request.method)
        return required is not None and user.has_permission_code(required)


class BranchScopedPermission(BasePermission):
    """Defence in depth for object access. The queryset is already scoped by
    `selectors.for_user`; this stops a view that forgot to scope from leaking an object.
    Out-of-scope objects raise a 404, never a 403."""

    branch_attr = "branch_id"

    def has_object_permission(self, request, view, obj) -> bool:
        branch_id = getattr(obj, getattr(view, "branch_attr", self.branch_attr))
        if branch_id not in allowed_branch_ids(request.user):
            raise NotFoundInBranch("Not found.")
        return True
