from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction

from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, Branch, Center, User
from apps.core.services.audit import record_audit

EDITABLE_FIELDS = ("name_ar", "name_en", "address", "phone", "is_active")


def _snapshot(branch: Branch) -> dict[str, Any]:
    return {"code": branch.code, **{f: getattr(branch, f) for f in EDITABLE_FIELDS}}


@transaction.atomic
def create_branch(
    *,
    user: User,
    code: str,
    name_ar: str,
    name_en: str = "",
    address: str = "",
    phone: str = "",
    ip: str | None = None,
) -> Branch:
    # One Center per deployment (ARCHITECTURE.md s10). Resale means a separate deployment, so more
    # than one Center here is a data error, not a case to guess at.
    # `Center.objects` hides soft-deleted rows, and the database allows one live Center at most.
    centers = list(Center.objects.order_by("id")[:2])
    if not centers:
        raise InvariantViolation("No live center exists.", code="center_missing")
    if len(centers) > 1:
        raise InvariantViolation("More than one live center exists.", code="center_ambiguous")
    try:
        with transaction.atomic():  # savepoint: a unique-code race must not poison the request
            branch = Branch.objects.create(
                center=centers[0],
                code=code,
                name_ar=name_ar,
                name_en=name_en,
                address=address,
                phone=phone,
                created_by=user,
                updated_by=user,
            )
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        if getattr(diag, "constraint_name", None) != "uniq_branch_code":
            raise  # a NOT NULL, FK or other failure is a bug, not a duplicate code
        raise ValidationFailed(
            "Branch code is already used.",
            code="branch_code_taken",
            field_errors={"code": ["Taken."]},
        ) from None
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
    if changes.get("is_active") is False and branch.is_active and not reason.strip():
        raise ValidationFailed(
            "A reason is required to deactivate a branch.",
            code="reason_required",
            field_errors={"reason": ["Required to deactivate."]},
        )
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
