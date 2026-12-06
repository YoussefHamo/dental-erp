"""Procedure catalogue and effective-dated prices (MONEY-RULES 4, 5)."""

from __future__ import annotations

from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Q

from apps.billing.models import DoctorBilling, DoctorGrade, Procedure, ProcedurePrice
from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, Branch, User
from apps.core.permissions import needs_money_edit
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


def newest_price(
    procedure: Procedure, branch_id: int | None, grade: DoctorGrade, on: date, company=None
) -> ProcedurePrice | None:
    """The price that applies on a day: this branch's own row, else the center row (branch NULL).

    A branch price and a center price starting on the same day resolve to the branch price, and
    two rows sharing a date resolve to the newest one, so the read is deterministic and never
    depends on row order (MONEY-RULES 4).
    """
    return (
        ProcedurePrice.objects.filter(
            Q(branch_id=branch_id) | Q(branch__isnull=True),
            procedure=procedure,
            grade=grade,
            company=company,
            effective_from__lte=on,
        )
        .order_by(F("branch_id").asc(nulls_last=True), "-effective_from", "-id")
        .first()
    )


def price_plan(branch_id: int | None, on: date, company=None) -> dict[tuple[int, int], dict]:
    """Per (procedure, grade): the price in force and the next one dated after today.

    Two bounded reads, each answering at most one row per service and grade (DISTINCT ON), so the
    price table can grow for years without this list growing with it: the price in force is the
    newest row at or before `on`, the queued one the earliest row after it. In both, this branch's
    row outranks the center row it would otherwise inherit. A queued change has to be visible, or
    the owner sets it a second time (MONEY-RULES 4).
    """
    scope = Q(branch_id=branch_id) | Q(branch__isnull=True)
    # This branch's own row before the center row it would otherwise inherit, then newest first.
    priority = (F("branch_id").asc(nulls_last=True),)
    current = (
        ProcedurePrice.objects.filter(scope, company=company, effective_from__lte=on)
        .order_by("procedure_id", "grade_id", *priority, "-effective_from", "-id")
        .distinct("procedure_id", "grade_id")
    )
    # A queued center row only applies while no branch row of its own is in force on or before its
    # date: the read prefers the branch row, so a center change behind a branch row already in
    # force would be a promise that never comes true. A center change dated before the branch's own
    # queued row does apply until that branch row takes over.
    branch_has_row = ProcedurePrice.objects.filter(
        branch_id=branch_id,
        company=company,
        procedure_id=OuterRef("procedure_id"),
        grade_id=OuterRef("grade_id"),
        # Only a branch row that applies on or before this center row's own date outranks it.
        effective_from__lte=OuterRef("effective_from"),
    )
    pending = (
        ProcedurePrice.objects.filter(scope, company=company, effective_from__gt=on)
        .filter(Q(branch_id=branch_id) | ~Exists(branch_has_row))
        # The next change that applies is the earliest dated one; on the same day the branch row
        # wins over the center row it would otherwise inherit.
        .order_by("procedure_id", "grade_id", "effective_from", *priority, "id")
        .distinct("procedure_id", "grade_id")
    )
    out: dict[tuple[int, int], dict] = {}
    for slot_name, rows in (("current", current), ("pending", pending)):
        for row in rows:
            key = (row.procedure_id, row.grade_id)
            out.setdefault(key, {"current": None, "pending": None})[slot_name] = row
    return out


def price_for(
    procedure: Procedure, branch_id: int, grade: DoctorGrade, on: date, company=None
) -> ProcedurePrice:
    """The cash list when company is None, else that company's own list. A company never falls
    back to the cash price (MONEY-RULES 25). A branch with no price of its own charges the
    center price (MONEY-RULES 4)."""
    price = newest_price(procedure, branch_id, grade, on, company)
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


@needs_money_edit
@transaction.atomic
def add_price(
    *,
    user: User,
    procedure_id: int,
    branch_id: int | None,
    grade_code: str,
    amount_pt: int,
    effective_from: date,
    company_id: int | None = None,
    ip=None,
) -> ProcedurePrice:
    """A price is never edited: a change is a new row with a later date (MONEY-RULES 4).

    `branch_id=None` writes the center row, the price every branch without its own
    inherits. It is the whole price book, so only a caller who sees every branch (the owner)
    may write it; a branch-scoped grant never reaches it."""
    if branch_id is None:
        if not user.role.all_branches:
            raise PermissionDeniedForRole("Only the owner sets a center price.")
        branch = None
    else:
        if branch_id not in allowed_branch_ids(user):
            raise NotFoundInBranch("Not found.")
        branch = Branch.objects.filter(pk=branch_id).first()
        if branch is None:
            raise ValidationFailed("Unknown procedure, grade or branch.")
        if not branch.is_active:
            raise ValidationFailed(
                "This branch is deactivated, so it takes no new price.",
                code="branch_inactive",
            )
    procedure = Procedure.objects.filter(pk=procedure_id).first()
    grade = DoctorGrade.objects.filter(code=grade_code).first()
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
    if procedure is None or grade is None:
        raise ValidationFailed("Unknown procedure, grade or branch.")
    # What this row replaces, so the audit log reads as a sentence: from 850.00 to 999.00.
    previous = newest_price(procedure, branch_id, grade, effective_from, company)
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
        before=None
        if previous is None
        else {
            "amount_pt": previous.amount_pt,
            "effective_from": previous.effective_from.isoformat(),
            "source": "branch" if previous.branch_id else "center",
        },
        after={
            "procedure": procedure.code,
            "grade": grade.code,
            "company": company.name if company else None,
            "branch": branch.code if branch else "center",
            "amount_pt": amount_pt,
            "effective_from": effective_from.isoformat(),
        },
        ip=ip,
    )
    return price
