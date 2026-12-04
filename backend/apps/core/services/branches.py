from __future__ import annotations

from typing import Any

from django.db import transaction

from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, Branch, Center, User
from apps.core.services.audit import record_audit

EDITABLE_FIELDS = ("name_ar", "name_en", "is_active")


def _snapshot(branch: Branch) -> dict[str, Any]:
    return {"code": branch.code, **{f: getattr(branch, f) for f in EDITABLE_FIELDS}}


@transaction.atomic
def create_branch(
    *, user: User, code: str, name_ar: str, name_en: str = "", ip: str | None = None
) -> Branch:
    center = Center.objects.order_by("id").first()
    if center is None:
        raise InvariantViolation("No center exists yet.", code="center_missing")
    if Branch.all_objects.filter(code=code).exists():
        raise ValidationFailed(
            "Branch code is already used.",
            code="branch_code_taken",
            field_errors={"code": ["Taken."]},
        )
    branch = Branch.objects.create(
        center=center,
        code=code,
        name_ar=name_ar,
        name_en=name_en,
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="branch",
        object_id=branch.pk,
        after=_snapshot(branch),
        ip=ip,
    )
    return branch


@transaction.atomic
def update_branch(
    *, user: User, branch: Branch, changes: dict[str, Any], ip: str | None = None, reason: str = ""
) -> Branch:
    branch = Branch.objects.select_for_update().get(pk=branch.pk)
    before = _snapshot(branch)
    for field, value in changes.items():
        if field not in EDITABLE_FIELDS:
            raise ValidationFailed(f"{field} cannot be changed.", code="field_not_editable")
        setattr(branch, field, value)
    after = _snapshot(branch)
    if before == after:
        return branch
    branch.updated_by = user
    branch.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="branch",
        object_id=branch.pk,
        before=before,
        after=after,
        reason=reason,
        ip=ip,
    )
    return branch
