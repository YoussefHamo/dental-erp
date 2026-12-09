"""Invoices: draft, price, discount, issue, void (MONEY-RULES 3-9)."""

from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.models import (
    BillingSettings,
    InstallmentPlan,
    Invoice,
    InvoiceCounter,
    InvoiceLine,
    InvoiceStatus,
    LineKind,
    Procedure,
)
from apps.billing.services.common import (
    lock_invoice_in_order,
    lock_shifts,
    net_paid,
    not_found,
    require_open_shift,
    today_cairo,
)
from apps.billing.services.pricing import grade_of, price_for
from apps.chart.models import ToothEntry
from apps.core.errors import InvariantViolation, PermissionDeniedForRole, ValidationFailed
from apps.core.models import AuditAction, Center, User
from apps.core.permissions import needs_money_edit
from apps.core.permissions_registry import P
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit
from apps.insurance.selectors import in_contract
from apps.patients.models import Patient, PayerType

MAX_LINES = 40
MAX_QUANTITY = 99
MIN_REASON = 3


@dataclass
class LineIn:
    procedure_id: int
    quantity: int = 1
    tooth: str = ""
    doctor_id: int | None = None
    discount_pt: int = 0
    discount_reason: str = ""


def _release_entries(invoice_id: int) -> None:
    """Imported here: the completed-procedure service reads this module's snapshots."""
    from apps.billing.services.completed import release_entries

    release_entries(invoice_id)


def _release_advances(invoice_id: int) -> None:
    """Imported here: the deposits service reads this module's helpers."""
    from apps.billing.services.advances import release_advances

    release_advances(invoice_id)
    from apps.billing.services.credits import release_credits

    release_credits(invoice_id)


def manager_limit_bp() -> int:
    center = Center.objects.first()
    row, _ = BillingSettings.objects.get_or_create(center=center)
    return row.manager_discount_limit_bp


def compute_totals(lines: list[tuple[int, int, int]], invoice_discount_pt: int) -> dict[str, int]:
    """lines: (quantity, unit_price_pt, line_discount_pt). The one place totals are made."""
    gross = sum(q * u for q, u, _ in lines)
    line_discounts = sum(d for _, _, d in lines)
    line_totals = sum(q * u - d for q, u, d in lines)
    if any(d < 0 or d > q * u for q, u, d in lines):
        raise InvariantViolation("A line discount cannot exceed the line.", code="discount_too_big")
    if invoice_discount_pt < 0 or invoice_discount_pt > line_totals:
        raise InvariantViolation(
            "The invoice discount cannot exceed what is left of the lines.", code="discount_too_big"
        )
    return {
        "gross_pt": gross,
        "discount_pt": line_discounts + invoice_discount_pt,
        "total_pt": gross - line_discounts - invoice_discount_pt,
    }


def totals_from_lines(inv: Invoice) -> dict[str, int]:
    """The invoice's money, read off its live lines. The one source of truth (rules 3, 8, 37).

    A charge whose reversal exists no longer stands: the reversal's line total cancels it, and
    its line discount goes with it, so الخصم only ever counts discounts on charges that still
    stand. Gross is the standing charges' price before their discounts, discount is their
    discounts plus the invoice discount, and total is what the patient owes on the invoice.
    Every line write ends by calling this - nothing is decremented in place."""
    lines = list(inv.lines.all())
    reversed_ids = {
        ln.reversal_of_id
        for ln in lines
        if ln.kind == LineKind.REVERSAL and ln.reversal_of_id is not None
    }
    gross = 0
    line_discounts = 0
    for ln in lines:
        if ln.kind == LineKind.REVERSAL or ln.pk in reversed_ids:
            continue
        gross += ln.quantity * ln.unit_price_pt
        line_discounts += ln.discount_pt
    discount = line_discounts + inv.invoice_discount_pt
    return {"gross_pt": gross, "discount_pt": discount, "total_pt": gross - discount}


def apply_totals(inv: Invoice, totals: dict[str, int]) -> None:
    inv.gross_pt = totals["gross_pt"]
    inv.discount_pt = totals["discount_pt"]
    inv.total_pt = totals["total_pt"]


def _check_discount_rights(user: User, totals: dict[str, int]) -> None:
    if totals["discount_pt"] == 0:
        return
    if not user.has_permission_code(P.INVOICES_DISCOUNT):
        raise PermissionDeniedForRole("You cannot give a discount.", code="discount_not_allowed")
    over = totals["discount_pt"] * 10_000 > totals["gross_pt"] * manager_limit_bp()
    if over and not user.has_permission_code(P.INVOICES_DISCOUNT_UNLIMITED):
        raise PermissionDeniedForRole(
            "This discount is above your limit. The owner has to give it.",
            code="discount_above_limit",
        )


def _check_reasons(lines: list[LineIn], invoice_discount_pt: int, reason: str) -> None:
    for i, ln in enumerate(lines):
        if ln.discount_pt and len(ln.discount_reason.strip()) < MIN_REASON:
            raise ValidationFailed(
                "A discount needs a reason.",
                field_errors={f"lines.{i}.discount_reason": ["required"]},
            )
    if invoice_discount_pt and len(reason.strip()) < MIN_REASON:
        raise ValidationFailed(
            "A discount needs a reason.", field_errors={"discount_reason": ["required"]}
        )


def _next_number(branch) -> str:
    counter, _ = InvoiceCounter.objects.select_for_update().get_or_create(branch=branch)
    counter.last += 1
    counter.save()
    return f"INV-{branch.code}-{counter.last:06d}"


def _snapshot(inv: Invoice) -> dict:
    return {
        "status": inv.status,
        "gross_pt": inv.gross_pt,
        "discount_pt": inv.discount_pt,
        "invoice_discount_pt": inv.invoice_discount_pt,
        "total_pt": inv.total_pt,
        "discount_reason": inv.discount_reason,
        "payer_type": inv.payer_type,
        "company_id": inv.company_id,
        "lines": [
            {
                "procedure": ln.procedure.code,
                "quantity": ln.quantity,
                "unit_price_pt": ln.unit_price_pt,
                "discount_pt": ln.discount_pt,
                "discount_reason": ln.discount_reason,
                "total_pt": ln.total_pt,
            }
            for ln in inv.lines.select_related("procedure").order_by("position")
        ],
    }


def _write_lines(
    inv: Invoice, lines: list[LineIn], invoice_discount_pt: int, reason: str, user: User
):
    if not lines or len(lines) > MAX_LINES:
        raise ValidationFailed("An invoice needs between 1 and 40 lines.", code="bad_lines")
    _check_reasons(lines, invoice_discount_pt, reason)
    grade_cache: dict[int, object] = {}
    built = []
    for ln in lines:
        if not 1 <= ln.quantity <= MAX_QUANTITY:
            raise ValidationFailed("Quantity must be 1 to 99.", code="bad_quantity")
        proc = Procedure.objects.filter(pk=ln.procedure_id, is_active=True).first()
        if proc is None:
            raise ValidationFailed("Unknown procedure.", code="unknown_procedure")
        doctor_id = ln.doctor_id or inv.doctor_id
        grade = grade_cache.get(doctor_id) or grade_of(doctor_id)
        grade_cache[doctor_id] = grade
        price = price_for(proc, inv.branch_id, grade, inv.invoice_date, inv.company)
        built.append((ln, proc, doctor_id, price))
    totals = compute_totals(
        [(ln.quantity, p.amount_pt, ln.discount_pt) for ln, _, _, p in built], invoice_discount_pt
    )
    _check_discount_rights(user, totals)
    existing = list(InvoiceLine.all_objects.filter(invoice=inv))
    top = max([x.position for x in existing], default=0)
    # Entries billed into this draft point at its lines; the rewrite must not orphan them.
    linked = (
        list(ToothEntry.objects.select_for_update(of=("self",)).filter(invoice_line__in=existing))
        if existing
        else []
    )
    for old in existing:
        if not old.is_deleted:
            old.delete()  # soft: the draft's history stays
    created = []
    for i, (ln, proc, doctor_id, price) in enumerate(built, start=1):
        created.append(
            InvoiceLine.objects.create(
                invoice=inv,
                position=top + i,
                procedure=proc,
                name_ar=proc.name_ar,
                tooth=ln.tooth.strip()[:4],
                doctor_id=doctor_id,
                price=price,
                quantity=ln.quantity,
                unit_price_pt=price.amount_pt,
                discount_pt=ln.discount_pt,
                discount_reason=ln.discount_reason.strip(),
                total_pt=ln.quantity * price.amount_pt - ln.discount_pt,
                created_by=user,
                updated_by=user,
            )
        )
    # An entry follows the line this rewrite wrote for it; an entry the edit dropped is
    # released, so it can be billed again (its old line is deleted history, never a pointer).
    taken: set[int] = set()
    for entry in linked:
        match = next(
            (
                c
                for c in created
                if c.pk not in taken
                and c.procedure_id == entry.procedure_type.billing_procedure_id
                and c.tooth == entry.tooth
            ),
            None,
        )
        if match is not None:
            taken.add(match.pk)
            entry.invoice_line = match
        else:
            entry.invoice_line = None
        entry.updated_by = user
        entry.save(update_fields=["invoice_line", "updated_by", "updated_at"])
    inv.invoice_discount_pt = invoice_discount_pt
    inv.discount_reason = reason.strip()
    apply_totals(inv, totals_from_lines(inv))
    inv.updated_by = user
    inv.save()


def _lock_invoice(user: User, pk: int) -> Invoice:
    inv = for_user(Invoice.objects.select_for_update(of=("self",)), user).filter(pk=pk).first()
    if inv is None:
        raise not_found()
    return inv


def _check_payer(patient: Patient) -> None:
    """A corporate invoice needs a company that is active and under contract today."""
    if patient.payer_type != PayerType.CORPORATE:
        return
    company = patient.company
    if company is None or not company.is_active:
        raise InvariantViolation(
            "This patient's company is not active. Change the payer first.",
            code="company_inactive",
        )
    if not in_contract(company, today_cairo()):
        raise InvariantViolation(
            f"{company.name} has no contract in force today. Change the payer first.",
            code="company_contract_ended",
        )


@transaction.atomic
def create_draft(
    *,
    user: User,
    patient: Patient,
    doctor_id: int,
    lines: list[LineIn],
    invoice_discount_pt: int = 0,
    discount_reason: str = "",
    notes: str = "",
    appointment_id: int | None = None,
    ip: str | None = None,
) -> Invoice:
    shift = require_open_shift(user, patient.branch_id)
    locked = lock_shifts(user, {shift.pk}).get(shift.pk)
    if locked is None or locked.closed_at is not None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    if appointment_id is not None:
        appt = Appointment.objects.filter(pk=appointment_id).first()
        if appt is None or appt.patient_id != patient.pk or appt.branch_id != patient.branch_id:
            raise ValidationFailed(
                "That appointment is not this patient's.", code="bad_appointment"
            )
    _check_payer(patient)
    inv = Invoice(
        patient=patient,
        payer_type=patient.payer_type,
        company_id=patient.company_id,
        medical_card_number=patient.medical_card_number,
        branch=patient.branch,
        doctor_id=doctor_id,
        appointment_id=appointment_id,
        shift=shift,
        invoice_date=today_cairo(),
        notes=notes.strip()[:500],
        created_by=user,
        updated_by=user,
    )
    inv.save()
    _write_lines(inv, lines, invoice_discount_pt, discount_reason, user)
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        after=_snapshot(inv),
        reason=inv.discount_reason,
        ip=ip,
    )
    return inv


@needs_money_edit  # lines, prices and discounts are money amounts
@transaction.atomic
def update_draft(
    *,
    user: User,
    invoice_id: int,
    doctor_id: int,
    lines: list[LineIn],
    invoice_discount_pt: int = 0,
    discount_reason: str = "",
    notes: str = "",
    ip: str | None = None,
) -> Invoice:
    inv = _lock_invoice(user, invoice_id)
    if inv.status != InvoiceStatus.DRAFT:
        raise InvariantViolation("An issued invoice is never edited.", code="invoice_not_draft")
    before = _snapshot(inv)
    inv.doctor_id = doctor_id
    inv.notes = notes.strip()[:500]
    _write_lines(inv, lines, invoice_discount_pt, discount_reason, user)
    after = _snapshot(inv)
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        before=before,
        after=after,
        reason=inv.discount_reason,
        ip=ip,
    )
    return inv


# The three `shift_closed` refusals in this file - which are load-bearing, and why
# ----------------------------------------------------------------------------------------------
# MONEY-RULES 17: closing a drawer writes its snapshot and refuses any later payment, refund or
# invoice in it. Three functions here ask "is this invoice's shift closed?", and they are not the
# same guard written three times:
#
#   issue()         LOAD-BEARING. Keep it. A draft must not become a numbered bill inside a drawer
#                   that has already been signed off: the bill would join a closed shift's invoice
#                   set after that shift's snapshot was written, and the cash it takes would have
#                   no drawer to be counted in. The override close (MONEY-RULES 17) makes this
#                   more reachable, not less: a closed drawer can now hold bills that still owe.
#
#   void()          LOAD-BEARING. Keep it. The drawer's counted cash and variance are already on
#                   the record, and a void would pull the bill out from under them, so a bill in a
#                   closed drawer is corrected with a refund. The order in void() is: the status
#                   checks, then this refusal, then `net_paid(inv.pk) != 0`. That last refusal is
#                   not a substitute for this one - an unpaid bill in a closed drawer is exactly
#                   the shape the override close creates.
#
#   delete_draft()  NOT load-bearing in money terms, but deliberate. A draft holds no cash and a
#                   close does not count it (rule 17), so no piaster turns on this refusal; it
#                   keeps a closed drawer's draft set frozen. It is the one of the three that
#                   could be dropped without moving money, and the one out of step with the rest
#                   of the file: update_draft() rewrites the lines and the discount of the same
#                   draft in the same closed shift with no such guard. Either both draft paths
#                   refuse or neither should, and that is a lock-order call as much as a policy
#                   one: update_draft() takes _lock_invoice, not lock_invoice_in_order(), so it
#                   skips the shift-row lock along with the guard. Until that is decided, do not
#                   read this guard as proof that a closed drawer's drafts are frozen.
#
# All three read `shift.closed_at` on the row that lock_invoice_in_order() locked, so each sees
# the shift under the lock rather than a stale read taken before it.
@transaction.atomic
def issue(*, user: User, invoice_id: int, ip: str | None = None) -> Invoice:
    inv, shift = lock_invoice_in_order(user, invoice_id)  # shifts first, then the invoice
    if inv.status != InvoiceStatus.DRAFT:
        raise InvariantViolation("Already issued.", code="invoice_not_draft")
    if inv.total_pt <= 0:
        raise InvariantViolation(
            "An invoice with nothing to pay cannot be issued.", code="empty_invoice"
        )
    # A bill with no drawer is issued for the branch: there is no closed shift to refuse it.
    if shift is not None and shift.closed_at is not None:
        raise InvariantViolation("This invoice's shift is closed.", code="shift_closed")
    before = {"status": inv.status, "number": None}
    # The number is taken last, inside this transaction: a refusal above rolls the counter back,
    # so the series has no gaps (e-invoicing needs an unbroken sequence).
    inv.number = _next_number(inv.branch)
    inv.status = InvoiceStatus.ISSUED
    inv.issued_at = timezone.now()
    inv.updated_by = user
    inv.save()
    # The patient's deposits go to the first invoice issued after them (MONEY-RULES 31).
    from apps.billing.services.advances import apply_advances

    advance_pt = apply_advances(inv, user=user)
    # What is still owed after the deposits comes off the patient's credit (rule 37).
    from apps.billing.services.credits import apply_credits

    credit_pt = apply_credits(inv, user=user)
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        before=before,
        after={
            "status": inv.status,
            "number": inv.number,
            "shift": inv.shift_id,
            "gross_pt": inv.gross_pt,
            "discount_pt": inv.discount_pt,
            "invoice_discount_pt": inv.invoice_discount_pt,
            "total_pt": inv.total_pt,
            "paid_pt": advance_pt + credit_pt,
            "advance_pt": advance_pt,
            "credit_pt": credit_pt,
            "remaining_pt": inv.total_pt - advance_pt - credit_pt,
        },
        ip=ip,
    )
    return inv


@transaction.atomic
def delete_draft(*, user: User, invoice_id: int, ip: str | None = None) -> None:
    """A draft never had a number and never took money, so discarding it leaves no trace in the
    series. The row is soft-deleted (hard delete is disabled app-wide) and the audit row stays."""
    inv, shift = lock_invoice_in_order(user, invoice_id)
    if inv.status != InvoiceStatus.DRAFT:
        raise InvariantViolation(
            "Only a draft is deleted. Void or refund an issued invoice.", code="invoice_not_draft"
        )
    # One of the three `shift_closed` guards in this file - see the block above issue() for which
    # of them are load-bearing. This one is not a money guard; it is the one out of step with
    # update_draft(), which edits the same draft in the same closed shift with no refusal.
    # A draft with no drawer has no closed shift behind it, so it can always be discarded: "no
    # shift" is not "a closed shift", the same way issue() and void() already read it. Reading it
    # the other way told a desk its drawer was closed when the draft had never had one.
    if shift is not None and shift.closed_at is not None:
        raise InvariantViolation("This invoice's shift is closed.", code="shift_closed")
    before = _snapshot(inv)
    for ln in InvoiceLine.objects.filter(invoice=inv):
        ln.delete()
    _release_entries(inv.pk)
    inv.delete()
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        before=before,
        ip=ip,
    )


@transaction.atomic
def void(*, user: User, invoice_id: int, reason: str, ip: str | None = None) -> Invoice:
    if len(reason.strip()) < MIN_REASON:
        raise ValidationFailed("A void needs a reason.", field_errors={"reason": ["required"]})
    inv, shift = lock_invoice_in_order(user, invoice_id)  # shifts first, then the invoice
    if inv.status == InvoiceStatus.VOID:
        raise InvariantViolation("Already void.", code="invoice_void")
    if inv.status == InvoiceStatus.DRAFT:
        raise InvariantViolation("Delete a draft instead of voiding it.", code="invoice_is_draft")
    # One of the three `shift_closed` guards in this file, and load-bearing: see the block above
    # issue(). The drawer's snapshot is signed; a bill in it is corrected with a refund, not a void.
    # A bill with no drawer has no closed shift behind it, so it can always be voided.
    if shift is not None and shift.closed_at is not None:
        raise InvariantViolation(
            "The shift is closed. Correct it with a refund, not an edit.", code="shift_closed"
        )
    if net_paid(inv.pk) != 0:
        raise InvariantViolation("Refund the payments first.", code="invoice_has_payments")
    before = {"status": inv.status, "total_pt": inv.total_pt}
    inv.status = InvoiceStatus.VOID
    inv.voided_at = timezone.now()
    inv.void_reason = reason.strip()
    inv.updated_by = user
    inv.save()
    _release_entries(inv.pk)
    _release_advances(inv.pk)
    for plan in InstallmentPlan.objects.filter(invoice=inv, is_active=True):
        plan.is_active = False  # a void invoice owes nothing, so it keeps no follow-up
        plan.updated_by = user
        plan.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        before=before,
        after={
            "status": inv.status,
            "number": inv.number,
            "total_pt": inv.total_pt,
            "paid_pt": 0,
            "remaining_pt": 0,
        },
        reason=inv.void_reason,
        ip=ip,
    )
    return inv
