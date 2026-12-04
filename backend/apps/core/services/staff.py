"""Per-person permission overrides the owner sets from Settings (spec 03-roles).

A role is the normal way to hold permissions; an override is the exception for one person - one
extra action they need, or one the role gives them that they should not have. A deny wins.
"""

from __future__ import annotations

from django.db import transaction

from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import Branch, Role, User, UserPermission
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
    if not staff.is_active:
        raise InvariantViolation("This person is deactivated.", code="inactive_staff")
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


def _assignment(user: User) -> dict:
    """What the audit compares: the role, the branches, and the person's own overrides."""
    return {
        "role": user.role.code,
        "branches": sorted(user.branches.values_list("code", flat=True)),
        "overrides": dict(user.permission_overrides.values_list("codename", "effect")),
    }


@transaction.atomic
def assign(
    *, user: User, staff_id: int, changes: dict, ip: str | None = None, reason: str = ""
) -> User:
    """Give one person a role and the branches they work in. The owner does this (spec 03-roles).

    Refused: changing your own role, a second owner, touching the owner's row, and branches on a
    role that already sees every branch."""
    staff = User.objects.select_for_update().select_related("role").filter(pk=staff_id).first()
    if staff is None:
        raise NotFoundInBranch("Not found.")
    if staff.role.code == OWNER:
        raise InvariantViolation(
            "The owner keeps the owner role and every branch.", code="owner_staff"
        )
    if not staff.is_active:
        raise InvariantViolation("This person is deactivated.", code="inactive_staff")
    role = staff.role
    if "role" in changes:
        if staff.pk == user.pk:
            raise InvariantViolation("You cannot change your own role.", code="own_role")
        role = Role.objects.filter(pk=changes["role"], is_deleted=False).first()
        if role is None:
            raise ValidationFailed(
                "Unknown role.",
                code="unknown_role",
                field_errors={"role": ["Unknown role."]},
            )
        if role.code == OWNER:
            raise InvariantViolation("There is one owner.", code="owner_role")
    branches: list[Branch] | None = None
    if "branches" in changes:
        wanted = list(dict.fromkeys(changes["branches"]))
        found = {
            branch.pk: branch for branch in Branch.objects.filter(pk__in=wanted, is_deleted=False)
        }
        if len(found) != len(wanted):
            raise ValidationFailed(
                "Unknown branch.",
                code="unknown_branch",
                field_errors={"branches": ["Unknown branch."]},
            )
        inactive = sorted(b.code for b in found.values() if not b.is_active)
        if inactive:
            raise ValidationFailed(
                "That branch is closed.",
                code="inactive_branch",
                field_errors={"branches": [f"Closed: {code}" for code in inactive]},
            )
        if role.all_branches and wanted:
            raise ValidationFailed(
                "This role sees every branch already.",
                code="all_branches_role",
                field_errors={"branches": ["Not needed: the role sees every branch."]},
            )
        branches = list(found.values())
    before = _assignment(staff)
    role_changed = staff.role_id != role.pk
    staff.role = role
    staff.save(update_fields=["role"])
    if role_changed:
        # A new role is a new start: the overrides were set against the old one.
        staff.permission_overrides.all().delete()
    if role.all_branches:
        # The role sees every branch, so the person's own branch rows would only mislead the screen.
        staff.branches.clear()
    elif branches is not None:
        staff.branches.set(branches)
    after = _assignment(staff)
    if before == after:
        return staff
    record_audit(
        action="staff.update",
        actor=user,
        object_type="core.User",
        object_id=staff.pk,
        before=before,
        after=after,
        reason=reason,
        ip=ip,
    )
    return staff
