"""Per-person permission overrides the owner sets from Settings (spec 03-roles).

A role is the normal way to hold permissions; an override is the exception for one person - one
extra action they need, or one the role gives them that they should not have. A deny wins.
"""

from __future__ import annotations

from django.db import transaction

from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import User, UserPermission
from apps.core.permissions_registry import ALL_PERMISSIONS, P, RoleCode
from apps.core.services.audit import record_audit

OWNER = RoleCode.OWNER.value


def staff_list():
    """Everyone active, with their role, branches and overrides."""
    return (
        User.objects.filter(is_active=True)
        .select_related("role")
        .prefetch_related("branches", "permission_overrides")
        .order_by("employee_id")
    )


def staff_by_id(pk: int) -> User | None:
    return (
        User.objects.filter(pk=pk)
        .select_related("role")
        .prefetch_related("branches", "permission_overrides")
        .first()
    )


def _checked(overrides) -> dict[str, str]:
    wanted: dict[str, str] = {}
    for row in overrides:
        codename = row["codename"]
        if codename not in ALL_PERMISSIONS:
            raise ValidationFailed(
                "Unknown permission.",
                field_errors={"overrides": [f"Unknown: {codename}"]},
                code="unknown_permission",
            )
        if codename == P.ROLES_MANAGE:
            raise ValidationFailed(
                "Only the owner manages roles and permissions.",
                field_errors={"overrides": ["Reserved for the owner."]},
                code="roles_manage_owner_only",
            )
        if codename in wanted:
            raise ValidationFailed(
                "A permission is set once.",
                field_errors={"overrides": [f"Twice: {codename}"]},
                code="duplicate_override",
            )
        wanted[codename] = row["effect"]
    return wanted


@transaction.atomic
def set_overrides(*, user: User, staff_id: int, overrides, ip: str | None = None) -> User:
    """Replace one person's overrides. The owner does this, and never for themselves."""
    staff = User.objects.select_for_update().select_related("role").filter(pk=staff_id).first()
    if staff is None:
        raise NotFoundInBranch("Not found.")
    if staff.pk == user.pk:
        raise InvariantViolation("You cannot change your own permissions.", code="own_permissions")
    if staff.role.code == OWNER:
        raise InvariantViolation(
            "The owner already holds every permission.", code="owner_permissions"
        )
    wanted = _checked(overrides)
    before = dict(staff.permission_overrides.values_list("codename", "effect"))
    if before == wanted:
        return staff
    staff.permission_overrides.all().delete()
    for codename, effect in sorted(wanted.items()):
        UserPermission.objects.create(user=staff, codename=codename, effect=effect)
    record_audit(
        action="staff.permissions_update",
        actor=user,
        object_type="core.User",
        object_id=staff.pk,
        before={"overrides": before},
        after={"overrides": wanted},
        ip=ip,
    )
    return staff
