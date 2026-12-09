"""Patient credit spent on the next invoice (MONEY-RULES 37, Youssef 9 Dec).

A credit is cash the clinic holds for the patient after an undo dropped a bill below what was
paid. The next invoice issued takes it, oldest first, up to what that invoice still needs, and the
rest stays on the patient. Asking it back is the ordinary refund ask on the payments it came from,
so there is no second way to move money.
"""

from __future__ import annotations

from django.utils import timezone

from apps.billing.models import CreditUse, Invoice, PatientCredit
from apps.billing.services.common import (
    advances_applied_pt,
    credit_left_pt,
    credits_applied_pt,
    net_paid,
    paid_toward,
)
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit


def apply_credits(inv: Invoice, *, user: User | None = None) -> int:
    """Spend the patient's credit on this invoice, oldest first. Returns what was applied.

    Call it under the invoice lock at issue, after the deposits: a deposit is the patient's own
    advance and goes first (rule 31), the credit takes what is still owed."""
    owing = (
        inv.total_pt - net_paid(inv.pk) - advances_applied_pt(inv.pk) - credits_applied_pt(inv.pk)
    )
    if owing <= 0:
        return 0
    applied = 0
    rows = (
        PatientCredit.objects.select_for_update(of=("self",))
        .filter(patient_id=inv.patient_id, is_deleted=False)
        .exclude(invoice_id=inv.pk)
        .select_related("invoice")
        .order_by("pk")
    )
    for credit in rows:
        if owing <= 0:
            break
        used = sum(u.amount_pt for u in CreditUse.objects.filter(credit=credit, is_deleted=False))
        amount = min(credit.amount_pt - used, credit_left_pt(credit.invoice), owing)
        if amount <= 0:
            continue
        CreditUse.objects.create(
            credit=credit,
            invoice=inv,
            amount_pt=amount,
            used_at=timezone.now(),
            created_by=user,
            updated_by=user,
        )
        owing -= amount
        applied += amount
        record_audit(
            action=AuditAction.UPDATE,
            actor=user or inv.created_by,
            branch=credit.branch,
            object_type="patient_credit",
            object_id=credit.pk,
            after={"credit_pt": credit.amount_pt, "used_on_invoice": inv.pk, "amount_pt": amount},
        )
    return applied


def release_credits(invoice_id: int) -> None:
    """A voided or undone invoice gives back exactly the credit it took."""
    for use in CreditUse.objects.filter(invoice_id=invoice_id, is_deleted=False):
        use.delete()


def give_back_held(inv: Invoice, *, user: User | None = None) -> int:
    """After a bill's total dropped, hand back what it holds beyond the new total.

    Each source goes back where it came from, last taken first: the credit, then the deposits.
    Returns what is left over, which is cash the bill holds and becomes a credit of its own.
    Only the part the new total no longer covers goes back, so a bill that still owes keeps what
    it needs (rule 37)."""
    from apps.billing.models import AdvanceUse

    excess = paid_toward(inv.pk) - inv.total_pt
    for model in (CreditUse, AdvanceUse):
        if excess <= 0:
            break
        for use in model.objects.filter(invoice=inv, is_deleted=False).order_by("-pk"):
            if excess <= 0:
                break
            take = min(excess, use.amount_pt)
            if take >= use.amount_pt:
                use.delete()
            else:
                use.amount_pt -= take
                use.updated_by = user
                use.save(update_fields=["amount_pt", "updated_by", "updated_at"])
            excess -= take
    return max(excess, 0)
