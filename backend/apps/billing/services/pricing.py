"""Procedure catalogue and effective-dated prices (MONEY-RULES 4, 5)."""

from __future__ import annotations

from datetime import date

from django.db import IntegrityError, transaction

from apps.billing.models import DoctorBilling, DoctorGrade, Procedure, ProcedurePrice
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, Branch, User
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit


def grade_of(doctor_id: int) -> DoctorGrade:
    row = DoctorBilling.objects.select_related("grade").filter(doctor_id=doctor_id).first()
    if row is None:
        raise InvariantViolation("This doctor has no grade, so no price applies.", code="no_grade")
    return row.grade


def ensure_billing_row(user: User, grade_code: str = "specialist") -> DoctorBilling:
    """Give a doctor-role user the billing row that prices their procedures (MONEY-RULES 27).

    Every path that creates a doctor calls this: without a grade the person cannot complete a
    procedure and any procedure they record carries no doctor. An existing row is left alone, so
    a grade the owner set is never overwritten."""
    row = DoctorBilling.objects.filter(doctor=user).first()
    if row is not None:
        return row
    grade = (
        DoctorGrade.objects.filter(code=grade_code).first()
        or DoctorGrade.objects.order_by("sort", "code").first()
    )
    if grade is None:
        raise InvariantViolation(
            "No doctor grade exists, so this doctor cannot be given one.", code="no_grade"
        )
    return DoctorBilling.objects.create(doctor=user, grade=grade)


def price_for(
    procedure: Procedure, branch_id: int, grade: DoctorGrade, on: date, company=None
) -> ProcedurePrice:
    """The cash list when company is None, else that company's own list. A company never falls
    back to the cash price (MONEY-RULES 25)."""
    price = (
        ProcedurePrice.objects.filter(
            procedure=procedure,
            branch_id=branch_id,
            grade=grade,
            company=company,
            effective_from__lte=on,
        )
        .order_by("-effective_from")
        .first()
    )
    if price is None and company is not None:
        raise InvariantViolation(
            f"{company.name} has no price for {procedure.name_ar} here on that day. "
            "Ask the owner to add it to the company price list.",
            code="no_company_price",
        )
    if price is None:
        raise InvariantViolation("No price for this procedure on that day.", code="no_price")
    return price


@transaction.atomic
def create_procedure(*, user: User, code: str, name_ar: str, category: str = "", ip=None):
    try:
        proc = Procedure.objects.create(
            code=code.strip().upper(), name_ar=name_ar.strip(), category=category.strip()
        )
    except IntegrityError as exc:
        raise InvariantViolation("That procedure code exists.", code="duplicate_code") from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        object_type="procedure",
        object_id=proc.pk,
        after={"code": proc.code, "name_ar": proc.name_ar},
        ip=ip,
    )
    return proc


@transaction.atomic
def add_price(
    *,
    user: User,
    procedure_id: int,
    branch_id: int,
    grade_code: str,
    amount_pt: int,
    effective_from: date,
    company_id: int | None = None,
    ip=None,
) -> ProcedurePrice:
    """A price is never edited: a change is a new row with a later date."""
    if branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    procedure = Procedure.objects.filter(pk=procedure_id).first()
    grade = DoctorGrade.objects.filter(code=grade_code).first()
    branch = Branch.objects.filter(pk=branch_id).first()
    company = None
    if company_id is not None:
        from apps.insurance.models import Company

        company = Company.objects.filter(pk=company_id).first()
        if company is None:
            raise ValidationFailed("Unknown company.")
        if company.kind == "percent":
            # A percent company takes a share of the center price; it has no list of its own.
            raise ValidationFailed(
                "This company takes a percent of the center price, so it has no price list.",
                code="percent_company_has_no_price_list",
            )
    if procedure is None or grade is None or branch is None:
        raise ValidationFailed("Unknown procedure, grade or branch.")
    try:
        with transaction.atomic():
            price = ProcedurePrice.objects.create(
                procedure=procedure,
                branch=branch,
                grade=grade,
                company=company,
                amount_pt=amount_pt,
                effective_from=effective_from,
            )
    except IntegrityError as exc:
        raise InvariantViolation(
            "A price already starts on that date; add a new one with a later date.",
            code="price_exists",
        ) from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="procedure_price",
        object_id=price.pk,
        after={
            "procedure": procedure.code,
            "grade": grade.code,
            "company": company.name if company else None,
            "amount_pt": amount_pt,
            "effective_from": effective_from.isoformat(),
        },
        ip=ip,
    )
    return price
