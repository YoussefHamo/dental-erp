"""Refund requests: the desk asks, the reviewer answers, the desk pays out (MONEY-RULES 14, 39).

An approved request is a promise the clinic made, not money that moved: it writes no payment row
and moves no cash until someone pays it out in their own open shift. That is why the approval is
checked again at the desk, under the invoice lock, and why a request can be canceled but never
quietly disappears.
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.billing.models import (
    Invoice,
    Payment,
    PaymentKind,
    RefundRequest,
    RefundStatus,
)
from apps.billing.selectors import refund_requests_for_user
from apps.billing.services import payments
from apps.billing.services.invoices import MIN_REASON
from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, User
from apps.core.permissions_registry import RoleCode
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit


def _snapshot(row: RefundRequest) -> dict:
    return {
        "invoice": row.invoice_id,
        "payment": row.payment_id,
        "status": row.status,
        "amount_pt": row.amount_pt,
        "requested_by": row.requested_by_id,
        "decided_by": row.decided_by_id,
        "paid_payment": row.paid_payment_id,
        "voucher_print_count": row.voucher_print_count,
        "voucher_last_printed_by": row.voucher_last_printed_by_id,
    }


def request_for_user(user: User, pk: int) -> RefundRequest:
    row = refund_requests_for_user(user).filter(pk=pk).first()
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


def refunded_pt(payment: Payment) -> int:
    """What has actually gone back out on this payment (rule 14)."""
    return Payment.objects.filter(refund_of=payment).aggregate(t=Sum("amount_pt"))["t"] or 0


def left_to_refund_pt(payment: Payment) -> int:
    return payment.amount_pt - refunded_pt(payment)


def promised_pt(payment: Payment, *, exclude: RefundRequest | None = None) -> int:
    """What is already promised out: the refunds paid, plus approvals not yet paid.

    An approval holds the money it names until it is paid or canceled, so a second approval cannot
    promise the same pounds twice. A `requested` row holds nothing: it is only a question.
    """
    rows = RefundRequest.objects.filter(payment=payment, status=RefundStatus.APPROVED)
    if exclude is not None:
        rows = rows.exclude(pk=exclude.pk)
    promised = rows.aggregate(t=Sum("amount_pt"))["t"] or 0
    return refunded_pt(payment) + promised


def _refund_reaches_spent_credit(payment: Payment, amount_pt: int, *, exclude=None) -> bool:
    """Whether this refund would pay out cash a later invoice already took as credit (rule 37).

    That money is on the other bill now. Only an invoice that left a credit behind is checked."""
    from apps.billing.services.common import credit_spent_pt, net_paid

    spent = credit_spent_pt(payment.invoice_id)
    if spent <= 0:
        return False
    rows = RefundRequest.objects.filter(invoice_id=payment.invoice_id, status=RefundStatus.APPROVED)
    if exclude is not None:
        rows = rows.exclude(pk=exclude.pk)
    promised = rows.aggregate(t=Sum("amount_pt"))["t"] or 0
    return amount_pt + int(promised) > net_paid(payment.invoice_id) - spent


@transaction.atomic
def request_refund(
    *,
    user: User,
    payment_id: int,
    amount_pt: int,
    reason: str,
    ip: str | None = None,
) -> RefundRequest:
    """The desk asks for money back. It moves nothing: no shift needed, no cash touched."""
    if amount_pt <= 0:
        raise ValidationFailed("Amount must be above zero.", field_errors={"amount": ["invalid"]})
    if len(reason.strip()) < MIN_REASON:
        raise ValidationFailed("A refund needs a reason.", field_errors={"reason": ["required"]})
    orig = (
        for_user(Payment.objects.select_related("invoice"), user)
        .filter(pk=payment_id, kind=PaymentKind.PAYMENT)
        .first()
    )
    if orig is None:
        # A refund of a refund is not a thing (rule 14): it is not found, not refused.
        raise NotFoundInBranch("Not found.")
    if RefundRequest.objects.filter(
        payment=orig, status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED)
    ).exists():
        raise InvariantViolation(
            "فيه طلب استرداد مفتوح على الدفعة دي. استنى الرد عليه.",
            code="refund_already_requested",
        )
    left = left_to_refund_pt(orig)
    if amount_pt > left:
        raise InvariantViolation(
            "That is more than is left to refund on this payment.",
            code="refund_too_big",
            details={"refundable_pt": left},
        )
    if _refund_reaches_spent_credit(orig, amount_pt):
        raise InvariantViolation(
            "جزء من الدفعة دي اتخصم من فاتورة تانية كرصيد للمريض.",
            code="refund_credit_spent",
        )
    try:
        # The savepoint is what lets a lost race be an answer instead of a broken transaction: the
        # unique constraint is the rule, and this is the same 409 the check above gives when two
        # desks ask at the same instant (reviewer, 6 Dec).
        with transaction.atomic():
            row = RefundRequest.objects.create(
                branch=orig.branch,
                invoice=orig.invoice,
                payment=orig,
                amount_pt=amount_pt,
                reason=reason.strip()[:300],
                requested_by=user,
                requested_at=timezone.now(),
                created_by=user,
            )
    except IntegrityError:
        raise InvariantViolation(
            "فيه طلب استرداد مفتوح على الدفعة دي. استنى الرد عليه.",
            code="refund_already_requested",
        ) from None
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=orig.branch,
        object_type="refund_request",
        object_id=row.pk,
        after=_snapshot(row),
        reason=row.reason,
        ip=ip,
    )
    return row


def _settle_reason(reason: str) -> str:
    """The reason the refunds screen shows, long enough to clear the desk's own rule."""
    from apps.billing.services.invoices import MIN_REASON

    base = "باقي المستحق للمريض على الفاتورة بعد قرار الشركة"
    text = (reason or "").strip()
    out = text or base
    return out[:300] if len(out) >= MIN_REASON else base


@transaction.atomic
def settle_owed_back(
    *, invoice_id: int, user: User, reason: str = "", ip: str | None = None
) -> int:
    """Ask for whatever the clinic is still holding for the patient on this bill.

    Two callers, one function, so they cannot drift apart (Main, 8 Dec): a late company decision
    that takes money off the bill, and a refund request on that bill that stopped blocking the rest
    because it was paid or cancelled. The bill's position is read after every drop it carries, and
    the deposit it spent is released before any cash is asked for. A promise the reviewer already
    approved is never raised here: the remainder waits for it to clear and is asked then.

    Returns what it newly asked for.
    """
    from apps.billing.models import AdvanceUse
    from apps.billing.services.common import credit_spent_pt, late_drops_pt, paid_toward

    invoice = Invoice.objects.select_for_update(of=("self",)).get(pk=invoice_id)
    total_drop = sum(drop["amount_pt"] for drop in late_drops_pt([invoice]))
    # Credit a later invoice took is not owed back: it paid that invoice (rule 37).
    owed_back = (
        paid_toward(invoice.pk)
        - credit_spent_pt(invoice.pk)
        - max(invoice.total_pt - total_drop, 0)
    )
    if owed_back <= 0:
        return 0
    asked = (
        RefundRequest.objects.filter(
            invoice=invoice, status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED)
        ).aggregate(t=Sum("amount_pt"))["t"]
        or 0
    )
    left = owed_back - int(asked)
    if left <= 0:
        return 0
    text = _settle_reason(reason)
    newly = 0

    # A deposit the bill took is the clinic's to hand straight back: no cash leaves, so it is
    # released first, oldest application first, and only as much as he is owed.
    for use in AdvanceUse.objects.filter(invoice=invoice, is_deleted=False).order_by(
        "used_at", "pk"
    ):
        if left <= 0:
            break
        amount = min(left, use.amount_pt)
        if amount >= use.amount_pt:
            use.delete()
        else:
            use.amount_pt -= amount
            use.updated_by = user
            use.save(update_fields=["amount_pt", "updated_by", "updated_at"])
        left -= amount

    for payment in Payment.objects.filter(invoice=invoice, kind=PaymentKind.PAYMENT).order_by(
        "received_at", "pk"
    ):
        if left <= 0:
            break
        room = left_to_refund_pt(payment)
        if room <= 0:
            continue
        open_row = RefundRequest.objects.filter(
            payment=payment, status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED)
        ).first()
        if open_row is not None:
            # An approved amount is the reviewer's promise, not something this path rewrites; an
            # asked one is raised, because the money it names is still the patient's.
            if open_row.status != RefundStatus.REQUESTED:
                continue
            promised = promised_pt(payment, exclude=open_row)
            top_up = min(left, payment.amount_pt - promised - open_row.amount_pt, room)
            if top_up <= 0:
                continue
            before = _snapshot(open_row)
            open_row.amount_pt += top_up
            open_row.reason = text
            open_row.updated_by = user
            open_row.save(update_fields=["amount_pt", "reason", "updated_by", "updated_at"])
            record_audit(
                action=AuditAction.UPDATE,
                actor=user,
                branch=open_row.branch,
                object_type="refund_request",
                object_id=open_row.pk,
                before=before,
                after=_snapshot(open_row),
                reason=text,
                ip=ip,
            )
            left -= top_up
            newly += top_up
            continue
        amount = min(left, room)
        row = RefundRequest.objects.create(
            branch=invoice.branch,
            invoice=invoice,
            payment=payment,
            amount_pt=amount,
            reason=text,
            requested_by=user,
            created_by=user,
        )
        record_audit(
            action=AuditAction.CREATE,
            actor=user,
            branch=row.branch,
            object_type="refund_request",
            object_id=row.pk,
            after=_snapshot(row),
            reason=row.reason,
            ip=ip,
        )
        left -= amount
        newly += amount
    return newly


def _lock(row: RefundRequest) -> RefundRequest:
    locked = (
        RefundRequest.objects.select_for_update(of=("self",))
        .select_related("payment", "invoice")
        .filter(pk=row.pk)
        .first()
    )
    if locked is None:
        raise NotFoundInBranch("Not found.")
    return locked


@transaction.atomic
def approve_refund(
    *, user: User, request_id: int, note: str = "", ip: str | None = None
) -> RefundRequest:
    """مراجع الشركات answers. He approves an amount, and it stays exactly that amount."""
    row = _lock(request_for_user(user, request_id))
    if row.status != RefundStatus.REQUESTED:
        raise InvariantViolation("الطلب ده اتقرر خلاص.", code="refund_not_requested")
    if row.requested_by_id == user.pk:
        # Four eyes, with no exception for the owner: the person who asked never answers.
        raise PermissionDeniedForRole(
            "مينفعش توافق على طلب استرداد أنت اللي طالبه.", code="refund_self_decision"
        )
    # The invoice lock is the one a payout takes, so an approval and a payout cannot cross.
    Invoice.objects.select_for_update(of=("self",)).get(pk=row.invoice_id)
    promised = promised_pt(row.payment, exclude=row)
    if row.amount_pt > row.payment.amount_pt - promised:
        raise InvariantViolation(
            "المبلغ ده أكبر من اللي فاضل على الدفعة بعد الاستردادات والموافقات التانية.",
            code="refund_too_big",
            details={"refundable_pt": row.payment.amount_pt - promised},
        )
    if _refund_reaches_spent_credit(row.payment, row.amount_pt, exclude=row):
        raise InvariantViolation(
            "جزء من الدفعة دي اتخصم من فاتورة تانية كرصيد للمريض.",
            code="refund_credit_spent",
        )
    before = _snapshot(row)
    row.status = RefundStatus.APPROVED
    row.decided_by = user
    row.decided_at = timezone.now()
    row.decision_note = note.strip()[:300]
    row.updated_by = user
    row.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="refund_request",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        reason=row.decision_note,
        ip=ip,
    )
    return row


@transaction.atomic
def reject_refund(
    *, user: User, request_id: int, note: str, ip: str | None = None
) -> RefundRequest:
    row = _lock(request_for_user(user, request_id))
    if row.status != RefundStatus.REQUESTED:
        raise InvariantViolation("الطلب ده اتقرر خلاص.", code="refund_not_requested")
    if row.requested_by_id == user.pk:
        raise PermissionDeniedForRole(
            "مينفعش ترفض طلب استرداد أنت اللي طالبه.", code="refund_self_decision"
        )
    if not note.strip():
        raise ValidationFailed(
            "الرفض محتاج سبب.", field_errors={"note": ["required"]}, code="refund_note_required"
        )
    before = _snapshot(row)
    row.status = RefundStatus.REJECTED
    row.decided_by = user
    row.decided_at = timezone.now()
    row.decision_note = note.strip()[:300]
    row.updated_by = user
    row.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="refund_request",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        reason=row.decision_note,
        ip=ip,
    )
    return row


@transaction.atomic
def execute_refund(*, user: User, request_id: int, ip: str | None = None) -> RefundRequest:
    """The desk pays an approved refund out, in the payer's own open shift."""
    row = _lock(request_for_user(user, request_id))
    if row.status != RefundStatus.APPROVED:
        raise InvariantViolation(
            "الاسترداد ده محتاج موافقة المراجع الأول.", code="refund_not_approved"
        )
    if row.decided_by_id == user.pk:
        # The reviewer cannot pay it out himself, the owner included (rule 39).
        raise PermissionDeniedForRole(
            "المراجع اللي وافق مينفعش هو اللي يصرف.", code="refund_approver_cannot_pay"
        )
    before = _snapshot(row)
    paid = payments.refund(user=user, approval=row, ip=ip)
    row.status = RefundStatus.PAID
    row.paid_payment = paid
    row.paid_by = user
    row.paid_at = paid.received_at
    row.updated_by = user
    row.save()
    # The promise stopped holding its money, so the bill is settled again: whatever the patient is
    # still owed beyond it is asked now, without waiting for another decision (Main, 8 Dec).
    settle_owed_back(invoice_id=row.invoice_id, user=user, ip=ip)
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="refund_request",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        ip=ip,
    )
    return row


@transaction.atomic
def cancel_refund(
    *, user: User, request_id: int, note: str, ip: str | None = None
) -> RefundRequest:
    """The valve, not the workflow: a promise nobody collected, taken back with a reason.

    The branch manager does this (or the owner). The reviewer sees every cancellation on his list.
    """
    row = _lock(request_for_user(user, request_id))
    if user.role.code not in (RoleCode.BRANCH_MANAGER, RoleCode.OWNER):
        raise PermissionDeniedForRole(
            "إلغاء موافقة استرداد شغل مدير الفرع.", code="refund_cancel_not_allowed"
        )
    if row.status not in (RefundStatus.REQUESTED, RefundStatus.APPROVED):
        raise InvariantViolation("الطلب ده مقفول خلاص.", code="refund_not_open")
    if not note.strip():
        raise ValidationFailed(
            "الإلغاء محتاج سبب.", field_errors={"note": ["required"]}, code="refund_note_required"
        )
    before = _snapshot(row)
    row.status = RefundStatus.CANCELED
    row.canceled_by = user
    row.canceled_at = timezone.now()
    row.cancel_note = note.strip()[:300]
    row.updated_by = user
    row.save()
    # The ask is gone, so nothing holds the rest any more: settle the bill again (Main, 8 Dec).
    settle_owed_back(invoice_id=row.invoice_id, user=user, ip=ip)
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="refund_request",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        reason=row.cancel_note,
        ip=ip,
    )
    return row


@transaction.atomic
def mark_voucher_printed(*, user: User, request_id: int, ip: str | None = None) -> RefundRequest:
    """The signed paper is the record; this says it came out of the printer, and how many times."""
    row = _lock(request_for_user(user, request_id))
    if row.status != RefundStatus.PAID:
        raise InvariantViolation("القسيمة بتتطبع بعد ما الاسترداد يتصرف.", code="refund_not_paid")
    before = _snapshot(row)
    now = timezone.now()
    if row.voucher_first_printed_at is None:
        row.voucher_first_printed_at = now
        row.voucher_first_printed_by = user
    # Every print overwrites the last one: whoever pulls a copy is the name that copy carries.
    row.voucher_last_printed_at = now
    row.voucher_last_printed_by = user
    row.voucher_print_count += 1
    row.updated_by = user
    row.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="refund_request",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        ip=ip,
    )
    return row
