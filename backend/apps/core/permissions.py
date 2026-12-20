"""Server-side permission and branch-scope guards."""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from .errors import NotFoundInBranch
from .models import Branch, User


def require_permission(code: str) -> type[BasePermission]:
    class _Permission(BasePermission):
        message = "ليست لديك صلاحية لتنفيذ هذا الإجراء"

        def has_permission(self, request, view) -> bool:
            user = request.user
            return bool(
                user
                and user.is_authenticated
                and isinstance(user, User)
                and user.has_perm_code(code)
            )

    _Permission.__name__ = f"Require_{code.replace('.', '_')}"
    return _Permission


def require_branch_access(user: User, branch_id: int) -> Branch:
    """Return active branch only if accessible by user; otherwise mask as 404 (IDOR defense)."""
    if branch_id not in user.allowed_branch_ids():
        raise NotFoundInBranch("الفرع غير موجود", code="branch_not_found")
    branch = Branch.objects.filter(pk=branch_id, is_active=True).first()
    if branch is None:
        raise NotFoundInBranch("الفرع غير موجود", code="branch_not_found")
    return branch
