"""In-app notifications (spec 03). One row per recipient; the bell reads them."""

from __future__ import annotations

from apps.core.models import Branch, Notification, User


def holders_of(codename: str, branch: Branch | None) -> list[User]:
    """Active people who may do `codename` in this branch (staff of it, or all-branches roles).

    A clinic's staff is small, so a pass over the people is clearer and safer than a permission
    join: grants and denies (UserPermission) are honoured by has_permission_code."""
    users = (
        User.objects.filter(is_active=True)
        .select_related("role")
        .prefetch_related("branches", "permission_overrides")
    )
    out = []
    for user in users:
        if not user.has_permission_code(codename):
            continue
        if branch is not None and not user.role.all_branches:
            if not any(b.pk == branch.pk for b in user.branches.all()):
                continue
        out.append(user)
    return out


def notify(
    *,
    users,
    kind: str,
    title_ar: str,
    body_ar: str = "",
    object_type: str = "",
    object_id: str | int = "",
    branch: Branch | None = None,
) -> None:
    rows = [
        Notification(
            user=user,
            kind=kind,
            title_ar=title_ar[:160],
            body_ar=body_ar[:500],
            object_type=object_type,
            object_id=str(object_id),
            branch=branch,
        )
        for user in dict.fromkeys(users)
    ]
    if rows:
        Notification.objects.bulk_create(rows)
