"""Deposits: money taken before an invoice exists (MONEY-RULES 27-30).

A deposit is not a payment and never sits on an invoice of its own. It waits on the patient and
the first invoice issued afterwards takes it, oldest deposit first, up to what that invoice still
needs. A voided invoice hands its deposits back unapplied, ready for the corrected invoice.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.billing.models import Advance, AdvanceUse, Invoice, PaymentMethod
from apps.billing.services.common import (
    advance_remaining_pt,
    advances_applied_pt,
    lock_shifts,
    net_paid,
    not_found,
    require_open_shift,
)
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit


def _snapshot(adv: Advance) -> dict:
    return {
        "patient": adv.patient_id,
        "method": adv.method,
        "amount_pt": adv.amount_pt,
        "reference": adv.reference,
        "remaining_pt": advance_remaining_pt(adv),
    }


@transaction.atomic
def take_advance(
    *,
    user: User,
    patient,
    method: str,
    amount_pt: int,
    reference: str = "",
    note: str = "",
    ip: str | None = None,
) -> Advance:
    if method not in PaymentMethod.values:
        raise ValidationFailed("Unknown payment method.", field_errors={"method": ["invalid"]})
    if amount_pt <= 0:
        raise ValidationFailed("Amount must be above zero.", field_errors={"amount": ["invalid"]})
    reference = reference.strip()
    if method != PaymentMethod.CASH and not reference:
        raise ValidationFailed(
            "This method needs a reference.", field_errors={"reference": ["required"]}
        )
    shift = require_open_shift(user, patient.branch_id)
    locked = lock_shifts(user, {shift.pk}).get(shift.pk)
    if locked is None or locked.closed_at is not None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    adv = Advance.objects.create(
        patient=patient,
        branch=patient.branch,
        shift=locked,
        method=method,
        amount_pt=amount_pt,
        reference=reference[:80],
        note=note.strip()[:300],
        received_at=timezone.now(),
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=adv.branch,
        object_type="advance",
        object_id=adv.pk,
        after=_snapshot(adv),
        ip=ip,
    )
    return adv


def apply_advances(inv: Invoice, *, user: User | None = None) -> int:
    """Spend the patient's unapplied deposits on this invoice, oldest first.

    Call it under the invoice lock at issue: that is the moment the invoice starts owing.
    Returns what was applied."""
    owing = inv.total_pt - net_paid(inv.pk) - advances_applied_pt(inv.pk)
    applied = 0
    if owing <= 0:
        return 0
    rows = (
        Advance.objects.select_for_update(of=("self",))
        .filter(patient_id=inv.patient_id, is_deleted=False)
        .order_by("pk")
    )
    for adv in rows:
        if owing <= 0:
            break
        left = advance_remaining_pt(adv)
        if left <= 0:
            continue
        amount = min(left, owing)
        AdvanceUse.objects.create(
            advance=adv,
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
            branch=adv.branch,
            object_type="advance",
            object_id=adv.pk,
            after=_snapshot(adv),
        )
    return applied


def release_advances(invoice_id: int) -> None:
    """A voided invoice gives back exactly the deposits it took, and only its own part of them."""
    for use in AdvanceUse.objects.filter(invoice_id=invoice_id, is_deleted=False):
        use.delete()


def advances_for_user(user: User):
    return for_user(
        Advance.objects.select_related("patient", "shift", "created_by", "updated_by"), user
    ).order_by("-id")


def advance_or_404(user: User, pk: int) -> Advance:
    adv = (
        for_user(Advance.objects.select_related("patient", "created_by", "updated_by"), user)
        .filter(pk=pk)
        .first()
    )
    if adv is None:
        raise not_found()
    return adv
