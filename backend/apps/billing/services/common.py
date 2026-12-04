"""Helpers shared by the money services."""

from __future__ import annotations

from datetime import date

from django.db.models import Q, Sum
from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import Payment, PaymentKind, Shift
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


def open_shift_of(user: User, branch_id: int) -> Shift | None:
    return Shift.objects.filter(user=user, branch_id=branch_id, closed_at__isnull=True).first()


def lock_shifts(user: User, ids: set[int]) -> dict[int, Shift]:
    """Lock shift rows in id order, always. Two cashiers paying each other's invoices would
    otherwise take the same two locks in opposite orders and deadlock."""
    rows = for_user(Shift.objects.select_for_update(of=("self",)), user).filter(pk__in=ids)
    return {s.pk: s for s in rows.order_by("pk")}


def require_open_shift(user: User, branch_id: int) -> Shift:
    shift = open_shift_of(user, branch_id)
    if shift is None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    return shift


def not_found() -> NotFoundInBranch:
    return NotFoundInBranch("Not found.")
