"""Installment promises (MONEY-RULES 15). A part never moves money."""

from __future__ import annotations

from datetime import date

from django.db import transaction

from apps.billing.models import Installment, InstallmentPlan, Invoice, InvoiceStatus
from apps.billing.services.common import not_found, paid_toward, today_cairo
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit


@transaction.atomic
def set_plan(
    *, user: User, invoice_id: int, parts: list[tuple[date, int]], ip: str | None = None
) -> InstallmentPlan:
    inv = (
        for_user(Invoice.objects.select_for_update(of=("self",)), user)
        .filter(pk=invoice_id)
        .first()
    )
    if inv is None:
        raise not_found()
    if inv.status != InvoiceStatus.ISSUED:
        raise InvariantViolation("Only an issued invoice has a plan.", code="invoice_not_payable")
    paid = paid_toward(inv.pk)
    balance = inv.total_pt - paid
    if balance <= 0:
        raise InvariantViolation("Nothing is left to pay.", code="nothing_due")
    if not 1 <= len(parts) <= 24:
        raise ValidationFailed("A plan has 1 to 24 parts.", code="bad_parts")
    today = today_cairo()
    last = None
    for due, amount in parts:
        if amount <= 0:
            raise ValidationFailed("Each part must be above zero.", code="bad_parts")
        if due < today:
            raise ValidationFailed("A due date cannot be in the past.", code="past_due_date")
        if last is not None and due <= last:
            raise ValidationFailed("Due dates must rise.", code="bad_parts")
        last = due
    if sum(a for _, a in parts) != balance:
        raise InvariantViolation(
            "The parts must add up to what is still owed.",
            code="plan_sum_mismatch",
            details={"balance_pt": balance},
        )
    old = InstallmentPlan.objects.filter(invoice=inv, is_active=True).first()
    if old is not None:
        old.is_active = False
        old.updated_by = user
        old.save()
    plan = InstallmentPlan.objects.create(
        invoice=inv, baseline_paid_pt=paid, created_by=user, updated_by=user
    )
    for i, (due, amount) in enumerate(parts, start=1):
        Installment.objects.create(plan=plan, position=i, due_date=due, amount_pt=amount)
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=inv.branch,
        object_type="installment_plan",
        object_id=plan.pk,
        before={"replaced": old.pk} if old else None,
        after={"parts": [[d.isoformat(), a] for d, a in parts], "baseline_paid_pt": paid},
        ip=ip,
    )
    return plan


def plan_status(inv: Invoice) -> dict | None:
    """Derived view: which parts are settled and which are overdue. Pure read."""
    plan = InstallmentPlan.objects.filter(invoice=inv, is_active=True).first()
    if plan is None:
        return None
    covered = max(0, paid_toward(inv.pk) - plan.baseline_paid_pt)
    today = today_cairo()
    out, running, follow_up = [], 0, None
    for part in plan.parts.order_by("position"):
        running += part.amount_pt
        settled = covered >= running
        partly = not settled and covered > running - part.amount_pt
        overdue = (not settled) and part.due_date < today
        if not settled and follow_up is None:
            follow_up = part.due_date
        out.append(
            {
                "position": part.position,
                "due_date": part.due_date,
                "amount_pt": part.amount_pt,
                "status": "paid" if settled else "partial" if partly else "due",
                "overdue": overdue,
                "outstanding_pt": 0 if settled else min(part.amount_pt, running - covered),
            }
        )
    # The parts must cover exactly what is still owed. A refund of money paid before the plan
    # was made raises the debt without reopening any part: say so, never look paid-up.
    remaining = inv.total_pt - paid_toward(inv.pk)
    uncovered = remaining - sum(p["outstanding_pt"] for p in out)
    if uncovered > 0:
        follow_up = today
    return {
        "needs_replan": uncovered > 0,
        "uncovered_pt": max(0, uncovered),
        "parts": out,
        "follow_up_date": follow_up,
        "overdue": any(p["overdue"] for p in out),
        "overdue_pt": sum(p["outstanding_pt"] for p in out if p["overdue"]),
    }
