"""Company writes: create and edit, always audited. A company is deactivated, never deleted: old
invoices point at it (MONEY-RULES 23-26)."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db import IntegrityError, transaction

from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit
from apps.insurance.models import Company

FIELDS = ("name", "is_active", "contract_start", "contract_end", "contact")


def snapshot(c: Company) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in FIELDS:
        v = getattr(c, f)
        out[f] = v.isoformat() if isinstance(v, date) else v
    return out


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    out = dict(values)
    out["name"] = " ".join(str(out.get("name", "")).split())
    if len(out["name"]) < 2:
        raise ValidationFailed("Enter the company name.", field_errors={"name": ["Required."]})
    start, end = out.get("contract_start"), out.get("contract_end")
    if start and end and end < start:
        raise ValidationFailed(
            "The contract cannot end before it starts.",
            field_errors={"contract_end": ["Before the start date."]},
        )
    out["contact"] = str(out.get("contact") or "").strip()
    return out


def _name_taken() -> InvariantViolation:
    return InvariantViolation("A company with that name exists.", code="duplicate_company")


@transaction.atomic
def create_company(*, user: User, values: dict[str, Any], ip: str | None = None) -> Company:
    clean = _clean(values)
    try:
        with transaction.atomic():
            company = Company.objects.create(
                created_by=user,
                updated_by=user,
                **{k: clean.get(k) for k in FIELDS if k in clean},
            )
    except IntegrityError as exc:
        raise _name_taken() from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        object_type="company",
        object_id=company.pk,
        after=snapshot(company),
        ip=ip,
    )
    return company


@transaction.atomic
def update_company(
    *, user: User, company_id: int, changes: dict[str, Any], ip: str | None = None
) -> Company:
    company = Company.objects.select_for_update().filter(pk=company_id).first()
    if company is None:
        from apps.core.errors import NotFoundInBranch

        raise NotFoundInBranch("Not found.")
    before = snapshot(company)
    merged = {**before, **{k: v for k, v in changes.items() if k in FIELDS}}
    merged["contract_start"] = (
        changes["contract_start"] if "contract_start" in changes else company.contract_start
    )
    merged["contract_end"] = (
        changes["contract_end"] if "contract_end" in changes else company.contract_end
    )
    clean = _clean(merged)
    for f in FIELDS:
        setattr(company, f, clean[f])
    after = snapshot(company)
    if before == after:
        return company
    company.updated_by = user
    try:
        with transaction.atomic():
            company.save()
    except IntegrityError as exc:
        raise _name_taken() from exc
    keys = [k for k in after if before.get(k) != after.get(k)]
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="company",
        object_id=company.pk,
        before={k: before[k] for k in keys},
        after={k: after[k] for k in keys},
        ip=ip,
    )
    return company
