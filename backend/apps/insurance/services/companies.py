"""Company writes: create and edit, always audited. A company is deactivated, never deleted: old
invoices point at it (MONEY-RULES 23-26)."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db import IntegrityError, transaction

from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.permissions import needs_money_edit
from apps.core.services.audit import record_audit
from apps.insurance.models import Company

FIELDS = (
    "name",
    "is_active",
    "kind",
    "payer_kind",
    "share_percent_bp",
    "contract_start",
    "contract_end",
    "contact",
)


def _refuse_percent_with_a_price_list(company_id: int) -> None:
    from apps.billing.models import ProcedurePrice

    if ProcedurePrice.objects.filter(company_id=company_id).exists():
        raise ValidationFailed(
            "This company has its own price list, so it cannot be a percent company.",
            code="company_has_prices",
        )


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
    kind = out.get("kind") or "price_list"
    percent = out.get("share_percent_bp")
    if kind == "percent":
        if percent in (None, ""):
            raise ValidationFailed(
                "Enter the company's share percent.",
                field_errors={"share_percent_bp": ["Required."]},
            )
        out["share_percent_bp"] = int(percent)
        if not 1 <= out["share_percent_bp"] <= 10000:
            raise ValidationFailed(
                "The percent must be between 0.01% and 100%.",
                field_errors={"share_percent_bp": ["Out of range."]},
            )
    else:
        out["share_percent_bp"] = None
    out["kind"] = kind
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


@needs_money_edit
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
    if clean["kind"] == "percent":
        _refuse_percent_with_a_price_list(company.pk)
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


@transaction.atomic
def set_coverage(*, user: User, company: Company, rows: list[dict], ip: str | None = None) -> list:
    """Replace a payer's coverage rules in one write, and say so in the audit log.

    One blank code is the blanket rule; a code row overrides it. Replacing the set rather than
    patching one row at a time keeps the rule readable: what the desk sees is what the payer says.
    """
    from apps.billing.models import Procedure
    from apps.insurance.models import PayerCoverage

    # Normalised once, here, so the stored code and the code a reader asks about are the same
    # shape: `fill` and `FILL` are one rule, not two.
    normalised = [
        {
            "procedure_code": (row.get("procedure_code") or "").strip().upper(),
            "is_covered": row.get("is_covered", True),
            "share_percent_bp": row.get("share_percent_bp"),
        }
        for row in rows
    ]
    seen: set[str] = set()
    for row in normalised:
        code = row["procedure_code"]
        if code in seen:
            raise ValidationFailed(
                "Two rules name the same procedure.",
                field_errors={"rules": [f"{code or 'blanket'} is listed twice."]},
                code="duplicate_coverage_rule",
            )
        seen.add(code)
    # A code nothing in the price book answers to would become a rule that never matches, and the
    # blanket row would silently decide instead: the desk would think it excluded a procedure the
    # payer still carries. One query for the whole set, not one per rule.
    named = {code for code in seen if code}
    known = set(Procedure.objects.filter(code__in=named).values_list("code", flat=True))
    unknown = sorted(named - known)
    if unknown:
        raise ValidationFailed(
            "No procedure in the price book has that code.",
            field_errors={"rules": [f"{code} is not a procedure code." for code in unknown]},
            code="unknown_procedure_code",
        )
    before = [
        {
            "procedure_code": r.procedure_code,
            "is_covered": r.is_covered,
            "share_percent_bp": r.share_percent_bp,
        }
        for r in company.coverages.filter(is_deleted=False).order_by("procedure_code")
    ]
    for row in company.coverages.filter(is_deleted=False):
        row.updated_by = user
        row.deleted_by = user  # saved by the soft delete, so the history says who removed it
        row.delete()  # soft: the payer's history stays readable
    made = []
    for row in normalised:
        made.append(
            PayerCoverage.objects.create(
                company=company,
                procedure_code=row["procedure_code"],
                is_covered=row["is_covered"],
                share_percent_bp=row["share_percent_bp"],
                created_by=user,
                updated_by=user,
            )
        )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=None,
        object_type="insurance.Company",
        object_id=company.pk,
        before={"coverage": before},
        after={
            "coverage": [
                {
                    "procedure_code": r.procedure_code,
                    "is_covered": r.is_covered,
                    "share_percent_bp": r.share_percent_bp,
                }
                for r in made
            ]
        },
        reason="coverage rule",
        ip=ip,
    )
    return made
