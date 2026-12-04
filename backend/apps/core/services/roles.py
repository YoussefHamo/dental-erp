"""Roles the owner edits from Settings (spec 03-roles: "وكل الصلاحيات قابلة للتعديل").

The registry seeds the eight system roles; this service lets the owner add roles and change what
any role holds. The owner role is the one exception: it carries every permission and is the way
back in, so it is never edited or deleted. Every change writes an audit row with before and after.
"""

from __future__ import annotations

from django.db import transaction

from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import Role, RolePermission, User
from apps.core.permissions_registry import ALL_PERMISSIONS, SYSTEM_ROLE_CODES, P, RoleCode
from apps.core.services.audit import record_audit

OWNER = RoleCode.OWNER.value


def _snapshot(role: Role) -> dict:
    return {
        "code": role.code,
        "name_ar": role.name_ar,
        "name_en": role.name_en,
        "all_branches": role.all_branches,
        "is_system": role.is_system,
        "permissions": sorted(role.permissions.values_list("codename", flat=True)),
    }


def _checked(codenames) -> list[str]:
    wanted = sorted(set(codenames or ()))
    unknown = [c for c in wanted if c not in ALL_PERMISSIONS]
    if unknown:
        raise ValidationFailed(
            "Unknown permission.",
            field_errors={"permissions": [f"Unknown: {', '.join(unknown)}"]},
            code="unknown_permission",
        )
    if P.ROLES_MANAGE in wanted:
        # Only the owner manages roles. Handing it out would make a second owner.
        raise ValidationFailed(
            "Only the owner manages roles and permissions.",
            field_errors={"permissions": ["Reserved for the owner."]},
            code="roles_manage_owner_only",
        )
    return wanted


@transaction.atomic
def create_role(
    *,
    user: User,
    code: str,
    name_ar: str,
    name_en: str,
    permissions=(),
    all_branches: bool = False,
    ip: str | None = None,
) -> Role:
    """A role the owner invents, with exactly the permissions given."""
    code = (code or "").strip().lower()
    if not code:
        raise ValidationFailed(
            "A role needs a code.", field_errors={"code": ["Required."]}, code="role_code_required"
        )
    if code in SYSTEM_ROLE_CODES:
        raise ValidationFailed(
            "That code belongs to a system role.",
            field_errors={"code": ["Taken."]},
            code="role_code_taken",
        )
    if Role.objects.filter(code=code).exists():
        raise ValidationFailed(
            "That code is taken.", field_errors={"code": ["Taken."]}, code="role_code_taken"
        )
    wanted = _checked(permissions)
    role = Role.objects.create(
        code=code,
        name_ar=name_ar.strip()[:60],
        name_en=name_en.strip()[:60],
        all_branches=all_branches,
        created_by=user,
        updated_by=user,
    )
    for codename in wanted:
        RolePermission.objects.create(role=role, codename=codename)
    record_audit(
        action="roles.create",
        actor=user,
        object_type="core.Role",
        object_id=role.pk,
        after=_snapshot(role),
        ip=ip,
    )
    return role


@transaction.atomic
def update_role(*, user: User, role_id: int, changes: dict, ip: str | None = None) -> Role:
    """Rename a role, move it off the branch scope, or replace what it holds."""
    role = Role.objects.select_for_update().filter(pk=role_id).first()
    if role is None:
        raise NotFoundInBranch("Not found.")
    if role.code == OWNER:
        raise InvariantViolation(
            "The owner role carries every permission and is not edited.", code="owner_role_fixed"
        )
    before = _snapshot(role)
    if "name_ar" in changes:
        role.name_ar = (changes["name_ar"] or "").strip()[:60]
    if "name_en" in changes:
        role.name_en = (changes["name_en"] or "").strip()[:60]
    if "all_branches" in changes:
        role.all_branches = bool(changes["all_branches"])
    role.updated_by = user
    role.save(update_fields=["name_ar", "name_en", "all_branches", "updated_by", "updated_at"])
    if "permissions" in changes:
        wanted = set(_checked(changes["permissions"]))
        held = set(role.permissions.values_list("codename", flat=True))
        for codename in sorted(wanted - held):
            RolePermission.objects.create(role=role, codename=codename)
        role.permissions.filter(codename__in=held - wanted).delete()
    after = _snapshot(role)
    if after == before:
        return role
    record_audit(
        action="roles.update",
        actor=user,
        object_type="core.Role",
        object_id=role.pk,
        before=before,
        after=after,
        ip=ip,
    )
    return role


@transaction.atomic
def delete_role(*, user: User, role_id: int, ip: str | None = None) -> Role:
    """Remove a role the owner invented. A system role and a role with people on it stay."""
    role = Role.objects.select_for_update().filter(pk=role_id).first()
    if role is None:
        raise NotFoundInBranch("Not found.")
    if role.is_system or role.code in SYSTEM_ROLE_CODES:
        raise InvariantViolation("A system role cannot be deleted.", code="system_role_fixed")
    if role.users.exists():
        raise InvariantViolation(
            "Move the people on this role to another one first.", code="role_in_use"
        )
    before = _snapshot(role)
    role.updated_by = user
    role.save(update_fields=["updated_by", "updated_at"])
    role.delete()
    record_audit(
        action="roles.delete",
        actor=user,
        object_type="core.Role",
        object_id=role.pk,
        before=before,
        ip=ip,
    )
    return role
