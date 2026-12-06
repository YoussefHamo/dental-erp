"""Payments and refunds (MONEY-RULES 10-14).

Lock order is always: shifts by id, then the invoice (see common.lock_shifts for why both
locks matter)."""

from __future__ import annotations

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.billing.models import (
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentKind,
    PaymentMethod,
    RefundRequest,
    RefundStatus,
)
from apps.billing.selectors import invoice_credit_pt
from apps.billing.services.common import (
    lock_shifts,
    net_paid,
    not_found,
    paid_toward,
    require_open_shift,
)
from apps.billing.services.invoices import MIN_REASON
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit


def _snapshot(p: Payment) -> dict:
    return {
        "kind": p.kind,
        "method": p.method,
        "amount_pt": p.amount_pt,
        "reference": p.reference,
        "invoice": p.invoice_id,
        "shift": p.shift_id,
        "late_collection": p.late_collection,
    }


def _money_state(inv: Invoice) -> dict:
    paid = net_paid(inv.pk)
    return {
        "invoice_total_pt": inv.total_pt,
        "invoice_paid_pt": paid,
        "invoice_remaining_pt": inv.total_pt - paid,
    }


def _invoice_unlocked(user: User, pk: int) -> Invoice:
    inv = for_user(Invoice.objects.select_related("shift"), user).filter(pk=pk).first()
    if inv is None:
        raise not_found()
    return inv


@transaction.atomic
def take_payment(
    *,
    user: User,
    invoice_id: int,
    method: str,
    amount_pt: int,
    reference: str = "",
    payer_name: str = "",
    note: str = "",
    ip: str | None = None,
) -> Payment:
    if method not in PaymentMethod.values:
        raise ValidationFailed("Unknown payment method.", field_errors={"method": ["invalid"]})
    if amount_pt <= 0:
        raise ValidationFailed("Amount must be above zero.", field_errors={"amount": ["invalid"]})
    reference = reference.strip()
    if method != PaymentMethod.CASH and not reference:
        raise ValidationFailed(
            "This method needs a reference.", field_errors={"reference": ["required"]}
        )
    probe = _invoice_unlocked(user, invoice_id)
    mine = require_open_shift(user, probe.branch_id)
    # A bill with no drawer yet has no shift row to lock; the invoice row below is what makes
    # two collectors queue, and the first of them stamps their drawer on it.
    locked = lock_shifts(user, {s for s in (mine.pk, probe.shift_id) if s is not None})
    my_shift = locked.get(mine.pk)
    if my_shift is None or my_shift.closed_at is not None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    inv = for_user(Invoice.objects.select_for_update(of=("self",)), user).get(pk=invoice_id)
    if inv.status != InvoiceStatus.ISSUED:
        raise InvariantViolation(
            "Only an issued invoice takes payments.", code="invoice_not_payable"
        )
    paid = paid_toward(inv.pk)
    remaining = inv.total_pt - paid
    if remaining <= 0:
        # Nothing is due: an undo can leave the invoice settled by a credit the clinic holds
        # for the patient (rule 37). Paying it would mean nothing, so say that, not "too much".
        credit = invoice_credit_pt(inv.pk)
        raise InvariantViolation(
            "This invoice is settled; nothing is due on it.",
            code="invoice_settled",
            details={"remaining_pt": 0, "credit_pt": credit},
        )
    if amount_pt > remaining:
        raise InvariantViolation(
            "That is more than the invoice still needs.",
            code="overpayment",
            details={"remaining_pt": remaining},
        )
    if inv.shift_id is None:
        # The bill belonged to the branch, not to a drawer: there was nothing to lock, and the
        # drawer taking the first money on it is the drawer it belongs to from here (Youssef,
        # 6 Dec). This is deliberate, not a missing lock.
        inv.shift = my_shift
        inv.updated_by = user
        inv.save(update_fields=["shift", "updated_by", "updated_at"])
    elif inv.shift_id != my_shift.pk and inv.shift.closed_at is None:
        # Two open drawers collecting on one bill would make the close of both lie.
        raise InvariantViolation(
            "الفاتورة دي على درج تاني مفتوح. تتحصل من الدرج اللي هي عليه، أو بعد ما يتقفل.",
            code="invoice_other_shift",
            details={"invoice_shift": inv.shift_id},
        )
    invoice_shift = locked.get(inv.shift_id) or inv.shift
    pay = Payment.objects.create(
        invoice=inv,
        branch=inv.branch,
        shift=my_shift,
        kind=PaymentKind.PAYMENT,
        method=method,
        amount_pt=amount_pt,
        reference=reference[:80],
        payer_name=payer_name.strip()[:120],
        note=note.strip()[:300],
        late_collection=invoice_shift.closed_at is not None,
        received_at=timezone.now(),
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=inv.branch,
        object_type="payment",
        object_id=pay.pk,
        after=_snapshot(pay) | _money_state(inv),
        ip=ip,
    )
    return pay


@transaction.atomic
def refund(*, user: User, approval: RefundRequest, ip: str | None = None) -> Payment:
    """Pay an approved refund out (MONEY-RULES 14, 39).

    Only `refunds.execute_refund` calls this: there is no path to a refund row that skips the
    reviewer. The approval fixes the amount and the reason, so the payment row, the shift close and
    the printed voucher all name what was actually agreed to.
    """
    if approval.status != RefundStatus.APPROVED:
        raise InvariantViolation(
            "الاسترداد ده محتاج موافقة المراجع الأول.", code="refund_not_approved"
        )
    orig = (
        for_user(Payment.objects.select_related("invoice"), user)
        .filter(pk=approval.payment_id, kind=PaymentKind.PAYMENT)
        .first()
    )
    if orig is None:
        raise not_found()
    amount_pt = approval.amount_pt
    mine = require_open_shift(user, orig.branch_id)
    locked = lock_shifts(
        user, {s for s in (mine.pk, orig.invoice.shift_id) if s is not None}
    )
    my_shift = locked.get(mine.pk)
    if my_shift is None or my_shift.closed_at is not None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    inv = for_user(Invoice.objects.select_for_update(of=("self",)), user).get(pk=orig.invoice_id)
    back = Payment.objects.filter(refund_of=orig).aggregate(t=Sum("amount_pt"))["t"] or 0
    if amount_pt > orig.amount_pt - back:
        raise InvariantViolation(
            "That is more than is left to refund on this payment.",
            code="refund_too_big",
            details={"refundable_pt": orig.amount_pt - back},
        )
    row = Payment.objects.create(
        invoice=inv,
        branch=inv.branch,
        shift=my_shift,
        kind=PaymentKind.REFUND,
        method=orig.method,
        amount_pt=amount_pt,
        reference=orig.reference,
        refund_of=orig,
        late_collection=locked[orig.invoice.shift_id].closed_at is not None,
        reason=approval.reason,
        payer_name=orig.payer_name,
        received_at=timezone.now(),
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=inv.branch,
        object_type="payment",
        object_id=row.pk,
        after=_snapshot(row)
        | {"refund_of": orig.pk, "refund_request": approval.pk, "approved_by": approval.decided_by_id}
        | _money_state(inv),
        reason=row.reason,
        ip=ip,
    )
    return row
