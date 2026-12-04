"""Read queries. Branch scoping lives here and nowhere else (SECURITY.md s4)."""

from __future__ import annotations

from django.db.models import QuerySet

from apps.core.models import AuditLog, Branch, User


def allowed_branch_ids(user: User) -> set[int]:
    if user is None or not getattr(user, "is_authenticated", False) or not user.is_active:
        return set()
    if user.role.all_branches:
        return set(Branch.objects.values_list("id", flat=True))
    return set(user.branches.filter(is_deleted=False).values_list("id", flat=True))


def for_user(queryset: QuerySet, user: User, *, branch_field: str = "branch") -> QuerySet:
    """Restrict a queryset to the user's allowed branches. Use "pk" for Branch itself."""
    return queryset.filter(**{f"{branch_field}__in": allowed_branch_ids(user)})


def branches_for_user(user: User) -> QuerySet[Branch]:
    return for_user(Branch.objects.all(), user, branch_field="pk").order_by("code")


def audit_logs_for_user(user: User) -> QuerySet[AuditLog]:
    """Branch rows only for the user's branches. Rows with no branch (logins, role changes)
    are visible to all-branch roles only."""
    qs = AuditLog.objects.select_related("actor", "branch")
    if user.role.all_branches:
        return qs
    return for_user(qs, user)
