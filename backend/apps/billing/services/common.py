"""Helpers shared by the money services."""

from __future__ import annotations

from datetime import date

from django.db.models import Q, Sum
from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import (
    AdvanceUse,
    CreditUse,
    Invoice,
    PatientCredit,
    Payment,
    PaymentKind,
    Shift,
)
from apps.core.errors import InvariantViolation, NotFoundInBranch
from apps.core.models import User
from apps.core.selectors import for_user


def today_cairo() -> date:
    return timezone.now().astimezone(CAIRO).date()


def net_paid(invoice_id: int) -> int:
    """Payments minus refunds, in piasters. Call it under the invoice row lock when it decides."""
    agg = Payment.objects.filter(invoice_id=invoice_id).aggregate(
        paid=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT)),
        back=Sum("amount_pt", filter=Q(kind=PaymentKind.REFUND)),
    )
    return int(agg["paid"] or 0) - int(agg["back"] or 0)


def late_drops_pt(invoices) -> list[dict]:
    """Every drop a late company decision put beside these bills, oldest decision first.

    The bill itself is never edited (rule 35), so its own total still asks for money these rows
    took off. The full amount of each row is returned: the statement prints what the company took
    back, and what the patient handed over beyond that is settled as a refund request, so the rows
    and the balance tell one story (Main, 8 Dec). `[{"adjustment": row, "amount_pt": counted}]`.
    """
    from apps.insurance.models import EntryAdjustment

    bills = list(invoices)
    out: list[dict] = []
    drops = (
        EntryAdjustment.objects.filter(
            entry__invoice_line__invoice__in=bills,
            patient_share_delta_pt__lt=0,
            is_deleted=False,
        )
        .select_related("entry__invoice_line")
        .order_by("applied_at", "pk")
    )
    for adjustment in drops:
        out.append({"adjustment": adjustment, "amount_pt": -adjustment.patient_share_delta_pt})
    return out


def advances_applied_pt(invoice_id: int) -> int:
    """Deposits this invoice has taken (MONEY-RULES 31). Part of what it has received."""
    agg = AdvanceUse.objects.filter(invoice_id=invoice_id, is_deleted=False).aggregate(
        t=Sum("amount_pt")
    )
    return int(agg["t"] or 0)


def advance_remaining_pt(advance) -> int:
    """What is left of one deposit: its amount less every live application."""
    used = AdvanceUse.objects.filter(advance=advance, is_deleted=False).aggregate(
        t=Sum("amount_pt")
    )
    return advance.amount_pt - int(used["t"] or 0)


def credits_applied_pt(invoice_id: int) -> int:
    """Patient credit this invoice has taken (MONEY-RULES 37). Part of what it has received."""
    agg = CreditUse.objects.filter(invoice_id=invoice_id, is_deleted=False).aggregate(
        t=Sum("amount_pt")
    )
    return int(agg["t"] or 0)


def credit_spent_pt(invoice_id: int) -> int:
    """What later invoices took out of the credits this invoice left behind."""
    agg = CreditUse.objects.filter(credit__invoice_id=invoice_id, is_deleted=False).aggregate(
        t=Sum("amount_pt")
    )
    return int(agg["t"] or 0)


def credit_left_pt(invoice) -> int:
    """What the clinic still holds for the patient on this invoice's credits.

    The credit is the cash the invoice holds beyond its own total (rule 11, rule 37), so a refund
    paid out of it shrinks it, and what later invoices took is not left. Derived on read."""
    credit = PatientCredit.objects.filter(invoice_id=invoice.pk, is_deleted=False).aggregate(
        t=Sum("amount_pt")
    )["t"]
    if not credit:
        return 0
    held = net_paid(invoice.pk) - invoice.total_pt
    return max(0, min(int(credit), held) - credit_spent_pt(invoice.pk))


def paid_toward(invoice_id: int) -> int:
    """Everything an invoice has received: payments minus refunds, plus the deposits and the
    patient credit it took."""
    return net_paid(invoice_id) + advances_applied_pt(invoice_id) + credits_applied_pt(invoice_id)


def branch_has_counters(branch_id: int) -> bool:
    """Whether this branch keeps named drawers at all. The counter rule only bites when it does."""
    from apps.appointments.models import Counter

    return Counter.objects.filter(branch_id=branch_id).exists()


def first_counter_id(branch) -> int | None:
    """The counter a seed opens a drawer on: the branch's first, or None in a branch with none."""
    from apps.appointments.models import Counter

    row = Counter.objects.filter(branch_id=branch.pk).order_by("sort_order", "pk").first()
    return row.pk if row else None


def open_shift_of(user: User, branch_id: int) -> Shift | None:
    return Shift.objects.filter(user=user, branch_id=branch_id, closed_at__isnull=True).first()


def lock_shifts(user: User, ids: set[int]) -> dict[int, Shift]:
    """Lock shift rows in id order, always.

    THE LOCK ORDER, everywhere in this app: shifts by id, then the invoice, then (only at issue)
    the number counter. The invoice lock is not redundant with the shift locks: a payment locks
    {its cashier's shift, the invoice's shift}, so a shift row serialises only the payments that
    touch it. Two payments on one invoice from different shifts share just the invoice row, and
    that row is what makes them queue. Do not delete it, and never take it before the shifts."""
    rows = for_user(Shift.objects.select_for_update(of=("self",)), user).filter(pk__in=ids)
    return {s.pk: s for s in rows.order_by("pk")}


def require_open_shift(user: User, branch_id: int) -> Shift:
    shift = open_shift_of(user, branch_id)
    if shift is None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    return shift


def not_found() -> NotFoundInBranch:
    return NotFoundInBranch("Not found.")


def lock_invoice_in_order(user: User, invoice_id: int) -> tuple[Invoice, Shift | None]:
    """Lock the invoice's shift, then the invoice. Use this for every write that locks both."""
    probe = for_user(Invoice.objects, user).filter(pk=invoice_id).first()
    if probe is None:
        raise not_found()
    # A bill with no drawer yet has no shift row to lock: there is nothing to serialise on
    # until someone takes money on it, and that path locks the invoice row itself.
    shifts = lock_shifts(user, {s for s in (probe.shift_id,) if s is not None})
    inv = (
        for_user(Invoice.objects.select_for_update(of=("self",)), user)
        .filter(pk=invoice_id)
        .first()
    )
    if inv is None:
        raise not_found()
    return inv, shifts.get(inv.shift_id)
