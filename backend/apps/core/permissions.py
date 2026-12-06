"""DRF permission classes: role check, then branch check (SECURITY.md s4)."""

from __future__ import annotations

import functools
import inspect

from rest_framework.permissions import BasePermission

from apps.core.errors import NotFoundInBranch, PermissionDeniedForRole
from apps.core.selectors import allowed_branch_ids


class RolePermission(BasePermission):
    """The view declares `permission_map = {"GET": "<codename>", ...}`.

    A method missing from the map is denied: fail closed. A tuple means any one of them will do,
    for the endpoints two different powers reach from their own side (Settings → Permissions).
    """

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        required = getattr(view, "permission_map", {}).get(request.method)
        if required is None:
            return False
        wanted = (required,) if isinstance(required, str) else tuple(required)
        return any(user.has_permission_code(code) for code in wanted)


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


def require_money_edit(user) -> None:
    """Editing an existing money amount, or the insurance part of one, is for the people who hold
    `money.edit` (owner, branch manager, company reviewer). Everyone else reads. Checked in the
    service that writes, so no screen and no other caller can skip it (Youssef, 6 Dec)."""
    if not user.has_permission_code("money.edit"):
        raise PermissionDeniedForRole(
            "You can read money amounts but not change them.", code="money_edit_forbidden"
        )


def needs_money_edit(func):
    """Decorator for a service that writes a money amount.

    The caller is the `user` argument, keyword or positional. Every service here takes it by
    keyword, but a positional caller must meet the same gate instead of dying on a KeyError
    through the decorator (reviewer, 6 Dec)."""

    positional = [
        p.name
        for p in inspect.signature(func).parameters.values()
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    user_at = positional.index("user") if "user" in positional else None

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        user = kwargs.get("user")
        if user is None and user_at is not None and len(args) > user_at:
            user = args[user_at]
        if user is None:
            raise TypeError(f"{func.__name__}() needs a user to check the money right")
        require_money_edit(user)
        return func(*args, **kwargs)

    return wrapper
