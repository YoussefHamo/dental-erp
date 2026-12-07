"""Shifts: open, total, close (MONEY-RULES 16-18)."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Sum
from django.utils import timezone

from apps.appointments.models import Counter
from apps.billing.models import (
    Advance,
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentKind,
    PaymentMethod,
    Shift,
)
from apps.billing.money import fmt_egp
from apps.billing.services.common import not_found
from apps.core.errors import InvariantViolation, PermissionDeniedForRole, ValidationFailed
from apps.core.models import AuditAction, Branch, User
from apps.core.permissions_registry import RoleCode
from apps.core.selectors import allowed_branch_ids, for_user
from apps.core.services.audit import record_audit


def can_override_close(user: User) -> bool:
    """Whether this person may close a drawer that still owes money, on the record.

    Owner or branch manager only: the desk cannot write off a patient's debt by closing its drawer.
    The screens read this answer from the payload instead of inferring it from a role code
    (Youssef, 6 Dec)."""
    return user.role.code in {RoleCode.OWNER.value, RoleCode.BRANCH_MANAGER.value}


def shift_totals(shift: Shift) -> dict:
    """Everything the close screen shows.

    A pure read of the payment rows and of the deposits taken in the shift."""
    rows = Payment.objects.filter(shift=shift)
    by_method = {
        m: {"payments_pt": 0, "refunds_pt": 0, "net_pt": 0, "deposits_pt": 0}
        for m in PaymentMethod.values
    }
    for r in rows.values("method", "kind").annotate(total=Sum("amount_pt")):
        key = "payments_pt" if r["kind"] == PaymentKind.PAYMENT else "refunds_pt"
        by_method[r["method"]][key] = int(r["total"])
    # A deposit is not a payment: it has no invoice yet. But its cash went into this drawer, so the
    # drawer owes it (MONEY-RULES 16 and 31). It belongs to the shift that took it, which is the
    # shift stored on the deposit row, and to no other: an invoice spending it later moves no cash.
    deposits = Advance.objects.filter(shift=shift, is_deleted=False)
    for r in deposits.values("method").annotate(total=Sum("amount_pt")):
        by_method[r["method"]]["deposits_pt"] = int(r["total"])
    for v in by_method.values():
        v["net_pt"] = v["payments_pt"] - v["refunds_pt"]
    cash = by_method[PaymentMethod.CASH]
    late_rows = rows.filter(late_collection=True)
    late = late_rows.filter(kind=PaymentKind.PAYMENT).aggregate(
        n=Count("id"), total=Sum("amount_pt")
    )
    late_back = late_rows.filter(kind=PaymentKind.REFUND).aggregate(
        n=Count("id"), total=Sum("amount_pt")
    )
    invoices = Invoice.objects.filter(shift=shift)
    cash_deposits = cash["deposits_pt"]
    expected = int(shift.opening_float_pt) + cash["net_pt"] + cash_deposits
    return {
        "opening_float_pt": int(shift.opening_float_pt),
        "cash_collected_pt": cash["payments_pt"],
        "cash_refunded_pt": cash["refunds_pt"],
        "cash_deposits_pt": cash_deposits,
        "deposits_pt": sum(v["deposits_pt"] for v in by_method.values()),
        "deposits_count": deposits.count(),
        "expected_cash_pt": expected,
        "by_method": by_method,
        "late_collections": {"count": late["n"], "total_pt": int(late["total"] or 0)},
        "late_refunds": {"count": late_back["n"], "total_pt": int(late_back["total"] or 0)},
        "invoices_issued": invoices.filter(status=InvoiceStatus.ISSUED).count(),
        "invoices_void": invoices.filter(status=InvoiceStatus.VOID).count(),
        "drafts": invoices.filter(status=InvoiceStatus.DRAFT).count(),
    }


@transaction.atomic
def open_shift(
    *, user: User, branch_id: int, opening_float_pt: int, counter_id: int | None = None, ip=None
) -> Shift:
    if branch_id not in allowed_branch_ids(user):
        raise not_found()
    branch = Branch.objects.get(pk=branch_id)
    if opening_float_pt < 0:
        raise ValidationFailed("Float cannot be negative.")
    counter = None
    if counter_id is None and Counter.objects.filter(branch_id=branch.pk).exists():
        # A branch that runs counters makes the counter part of opening a shift: without one the
        # cashier's money list answers for no drawer at all, which is a blank screen with no
        # explanation (reviewer, 6 Dec). A branch with no counters is a normal centre.
        raise ValidationFailed(
            "اختار الكاونتر اللي انت قاعد عليه قبل ما تفتح الشفت.",
            code="counter_required",
            field_errors={"counter": ["Required in this branch."]},
        )
    if counter_id is not None:
        # Display only: the counter says where the person is sitting. It never decides what can be
        # booked, and a shift without one is a normal shift.
        counter = Counter.objects.filter(pk=counter_id, branch_id=branch.pk).first()
        if counter is None:
            raise ValidationFailed(
                "الكونتر ده مش في الفرع.",
                code="counter_not_in_branch",
                field_errors={"counter": [str(counter_id)]},
            )
    try:
        with transaction.atomic():
            shift = Shift.objects.create(
                branch=branch,
                user=user,
                opened_at=timezone.now(),
                opening_float_pt=opening_float_pt,
                counter=counter,
                created_by=user,
                updated_by=user,
            )
    except IntegrityError as exc:
        raise InvariantViolation(
            "You already have an open shift in this branch.", code="shift_already_open"
        ) from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="shift",
        object_id=shift.pk,
        after={"opening_float_pt": opening_float_pt, "counter_id": counter_id},
        ip=ip,
    )
    return shift


@transaction.atomic
def close_shift(
    *,
    user: User,
    shift_id: int,
    counted_cash_pt: int,
    note: str = "",
    override_reason: str = "",
    ip=None,
) -> Shift:
    shift = (
        for_user(Shift.objects.select_for_update(of=("self",)), user).filter(pk=shift_id).first()
    )
    if shift is None:
        raise not_found()
    if shift.user_id != user.pk and not (can_override_close(user) and override_reason.strip()):
        # The cashier closes their own drawer. The owner or the branch manager can close it for
        # them, but only on the record: the reason is the difference between an override and
        # someone quietly closing another person's cash (Youssef, 6 Dec).
        raise PermissionDeniedForRole(
            "Only the cashier closes their own shift, or the owner or branch manager with a "
            "written reason.",
            code="shift_other_cashier",
        )
    if shift.closed_at is not None:
        raise InvariantViolation("This shift is already closed.", code="shift_closed")
    if counted_cash_pt < 0:
        raise ValidationFailed("Counted cash cannot be negative.")
    # Payments take this same row lock, so every payment that committed is in the totals and any
    # that arrives later is refused (MONEY-RULES 17).
    # An unissued draft holds no cash, so it never blocks a close: a doctor's completion must not
    # be able to stop a cashier closing a drawer they never touched (Youssef, 6 Dec). A bill that
    # still owes money is different - closing with it unpaid is the manager's call, on the record.
    from apps.billing import selectors

    owing = list(
        Invoice.objects.filter(shift=shift, status=InvoiceStatus.ISSUED)
        .annotate(received_pt=selectors._received_pt())
        .filter(total_pt__gt=F("received_pt"))
        .select_related("patient")
        .order_by("pk")
    )
    if owing and not (can_override_close(user) and override_reason.strip()):
        # The screen draws this list: the patient, the bill to open and what it still owes. The
        # same refusal serves the desk (ask a manager) and the manager (write why and close).
        raise InvariantViolation(
            "الدرج ده لسه عليه فواتير عليها فلوس. تتحصل الأول، أو يقفله المدير أو صاحب العيادة "
            "بسبب مكتوب.",
            code="shift_unpaid_patients",
            details={
                "patients": [
                    {
                        "id": inv.patient_id,
                        "name": inv.patient.full_name,
                        "invoice_id": inv.pk,
                        "invoice_number": inv.number or "",
                        "owed": fmt_egp(inv.total_pt - inv.received_pt),
                    }
                    for inv in owing
                ],
                "can_override_close": can_override_close(user),
            },
        )
    totals = shift_totals(shift)
    shift.expected_cash_pt = totals["expected_cash_pt"]
    shift.counted_cash_pt = counted_cash_pt
    shift.variance_pt = counted_cash_pt - totals["expected_cash_pt"]
    shift.totals = totals
    shift.note = note.strip()[:500]
    shift.closed_at = timezone.now()
    shift.closed_by = user
    shift.updated_by = user
    shift.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=shift.branch,
        object_type="shift",
        object_id=shift.pk,
        before={"closed": False},
        after={
            "closed": True,
            "expected_cash_pt": shift.expected_cash_pt,
            "counted_cash_pt": counted_cash_pt,
            "variance_pt": shift.variance_pt,
            "override_reason": override_reason.strip(),
            "unpaid_patients": len(owing),
        },
        reason=override_reason.strip() or shift.note,
        ip=ip,
    )
    return shift


@transaction.atomic
def review_shift(*, user: User, shift_id: int, note: str = "", ip=None) -> Shift:
    """A manager confirms a closed shift. Review never changes a number (MONEY-RULES 18)."""
    shift = (
        for_user(Shift.objects.select_for_update(of=("self",)), user).filter(pk=shift_id).first()
    )
    if shift is None:
        raise not_found()
    if shift.closed_at is None:
        raise InvariantViolation("Only a closed shift is reviewed.", code="shift_open")
    if shift.reviewed_at is not None:
        raise InvariantViolation("This shift is already reviewed.", code="shift_already_reviewed")
    note = (note or "").strip()[:500]
    # A difference between the counted and the expected cash needs a reason on the record.
    if shift.variance_pt not in (None, 0) and not note:
        raise ValidationFailed(
            "Write why the counted cash differs from the expected cash.",
            code="review_note_required",
        )
    shift.reviewed_by = user
    shift.reviewed_at = timezone.now()
    shift.review_note = note
    shift.updated_by = user
    shift.save(
        update_fields=["reviewed_by", "reviewed_at", "review_note", "updated_by", "updated_at"]
    )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=shift.branch,
        object_type="shift",
        object_id=shift.pk,
        before={"reviewed": False},
        after={"reviewed": True, "review_note": note, "variance_pt": shift.variance_pt},
        ip=ip,
    )
    return shift
