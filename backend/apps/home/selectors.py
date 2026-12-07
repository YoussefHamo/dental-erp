"""The home screen's reads.

Every number here is borrowed from the app that owns it: appointments from
`appointments.selectors`, money from `billing.selectors` (the same `payments_in_money_scope` /
`invoices_in_money_scope` / `invoice_money` the invoice and shift screens read), patients from
`patients.selectors`. Nothing is stored and no table is added: if a number cannot be computed
from what already exists, it is left out rather than invented.

Scoping is `for_user` everywhere, through those selectors, so an owner sees every branch and a
manager only their own. A cashier's money block answers for the drawer they stood behind: the
money selectors carry `money.own_shift` (MONEY-RULES 38), so reception counts its own shift's
collections and no one else's. A doctor's appointments come back narrowed to their own schedule by
`appointments_for_user` (they hold no booking right), and the money block is absent for anyone
without `invoices.read` - a doctor never sees money, not even their own branch's.
"""

from __future__ import annotations

from datetime import date, datetime

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.appointments.models import Status
from apps.appointments.selectors import appointments_for_user
from apps.appointments.services.schedule import day_bounds
from apps.billing.models import InvoiceStatus, PaymentKind, PaymentMethod
from apps.billing.selectors import (
    invoice_money,
    invoices_in_money_scope,
    payments_in_money_scope,
)
from apps.billing.services.common import today_cairo
from apps.core.models import User
from apps.core.permissions_registry import P
from apps.core.selectors import branches_for_user
from apps.patients.selectors import patients_for_user

# A visit the clinic still has something to do with: booked, confirmed, arrived, or in the chair.
PENDING = (Status.BOOKED, Status.CONFIRMED, Status.ARRIVED, Status.PROGRESS)
# The calendar's own rule for "late" (frontend/src/features/appointments/time.ts): a booked or
# confirmed visit whose hour has passed without the patient arriving. Arrived and in the chair are
# not late - the patient is in the building. Nothing stores it; it is read against the clock.
LATE = (Status.BOOKED, Status.CONFIRMED)

# How many upcoming visits the team home lists.
NEXT_LIMIT = 5


def can_see_money(user: User) -> bool:
    return user.has_permission_code(P.INVOICES_READ)


def can_see_appointments(user: User) -> bool:
    return user.has_permission_code(P.APPOINTMENTS_READ)


def sees_own_schedule_only(user: User) -> bool:
    """A doctor holds appointments.read but not appointments.write, and the appointments
    selector narrows their queryset to their own column. The home follows the same rule."""
    return not user.has_permission_code(P.APPOINTMENTS_WRITE)


def appointments_on(user: User, day: date, branch=None):
    start, end = day_bounds(day)
    rows = appointments_for_user(user).filter(start__gte=start, start__lt=end)
    return rows.filter(branch=branch) if branch is not None else rows


def payments_on(user: User, day: date, branch=None):
    start, end = day_bounds(day)
    rows = payments_in_money_scope(user).filter(received_at__gte=start, received_at__lt=end)
    return rows.filter(branch=branch) if branch is not None else rows


def status_counts(appointments) -> dict[str, int]:
    """Every status, including the ones with no visit that day: a missing key would read as a
    broken chip on the screen rather than as zero."""
    counts = {s.value: 0 for s in Status}
    for row in appointments.values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    return counts


def money_on(user: User, day: date, branch=None) -> dict | None:
    """What came in that day and what today's issued invoices still owe.

    `collected` is payments minus refunds across every method - the sum of the shift screen's
    per-method net column for that day. `cash` is the cash part of it, which is the figure the
    shift screen calls "كاش محصّل". Both are read from Payment rows, never from a stored total.
    """
    if not can_see_money(user):
        return None
    totals = payments_on(user, day, branch).aggregate(
        paid=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT)),
        refunded=Sum("amount_pt", filter=Q(kind=PaymentKind.REFUND)),
        cash=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT, method=PaymentMethod.CASH)),
        cash_refunded=Sum(
            "amount_pt", filter=Q(kind=PaymentKind.REFUND, method=PaymentMethod.CASH)
        ),
    )
    invoices = invoices_in_money_scope(user).filter(status=InvoiceStatus.ISSUED, invoice_date=day)
    if branch is not None:
        invoices = invoices.filter(branch=branch)
    issued = list(invoices)
    # `invoice_money` is the invoice screen's own arithmetic: the remaining it prints per invoice.
    outstanding = sum(invoice_money(inv)["remaining_pt"] for inv in issued)
    return {
        "collected_pt": (totals["paid"] or 0) - (totals["refunded"] or 0),
        "cash_pt": (totals["cash"] or 0) - (totals["cash_refunded"] or 0),
        "refunded_pt": totals["refunded"] or 0,
        "outstanding_pt": outstanding,
        "invoices_issued": len(issued),
    }


def branch_rows(user: User, day: date, branch=None) -> list[dict]:
    """One row per branch the user may see, in branch-code order. `collected_pt` is None where
    the user has no money right, so the screen never draws a money column for them."""
    branches = list(branches_for_user(user))
    if branch is not None:
        branches = [b for b in branches if b.pk == branch.pk]
    rows = {
        b.pk: {
            "id": b.pk,
            "code": b.code,
            "name_ar": b.name_ar,
            "appointments": 0,
            "collected_pt": None,
        }
        for b in branches
    }
    if can_see_appointments(user):
        for row in appointments_on(user, day, branch).values("branch_id").annotate(n=Count("id")):
            if row["branch_id"] in rows:
                rows[row["branch_id"]]["appointments"] = row["n"]
    if can_see_money(user):
        for row in (
            payments_on(user, day, branch)
            .values("branch_id")
            .annotate(
                paid=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT)),
                refunded=Sum("amount_pt", filter=Q(kind=PaymentKind.REFUND)),
            )
        ):
            if row["branch_id"] in rows:
                rows[row["branch_id"]]["collected_pt"] = (row["paid"] or 0) - (row["refunded"] or 0)
    # The branch that is actually working comes first; the quiet ones stay, at the bottom.
    return sorted(
        (rows[b.pk] for b in branches),
        key=lambda r: (-r["appointments"], -(r["collected_pt"] or 0), r["code"]),
    )


def patients_on(user: User, day: date, branch=None) -> dict | None:
    """Seen: distinct patients whose visit that day is done. New: patients registered that day."""
    if not user.has_permission_code(P.PATIENTS_READ):
        return None
    start, end = day_bounds(day)
    seen = (
        appointments_on(user, day, branch)
        .filter(status=Status.DONE)
        .values("patient_id")
        .distinct()
        .count()
    )
    registered = patients_for_user(user).filter(created_at__gte=start, created_at__lt=end)
    if branch is not None:
        registered = registered.filter(branch=branch)
    new = registered.count()
    return {"seen": seen, "new": new}


def appointment_row(a) -> dict:
    return {
        "id": a.pk,
        "start": a.start.isoformat(),
        "end": a.end.isoformat(),
        "status": a.status,
        "reason": a.reason,
        "patient": {
            "id": a.patient_id,
            "full_name": a.patient.full_name,
            "file_number": a.patient.file_number,
        },
        "doctor": {"id": a.doctor_id, "full_name": a.doctor.full_name},
        "branch": {"id": a.branch_id, "code": a.branch.code},
    }


WAITING_LIMIT = 8


def approvals_waiting(user: User) -> dict | None:
    """The reviewer's own queue on his landing screen (Youssef, 7 Dec).

    Every request still waiting for his answer, in his branches, oldest first, for as long as it
    is unanswered: it leaves the block only when he decides it. A row the server would refuse a
    decision on (reversed after it was sent) is not listed, so nothing here cannot be answered.
    None for anyone who cannot decide, so the block is not drawn for them.
    """
    if not user.has_permission_code(P.APPROVALS_DECIDE):
        return None
    from apps.insurance.models import ApprovalStatus
    from apps.insurance.selectors import approvals_for_user

    rows = approvals_for_user(user).filter(
        status=ApprovalStatus.REQUESTED, reversed_after_sent=False
    )
    total = rows.count()
    return {
        "count": total,
        "rows": [
            {
                "id": r.pk,
                "patient_name": r.patient.full_name,
                "company": r.company.name,
                "procedure": r.entry.procedure_type.name_ar,
                "tooth": r.entry.tooth,
                "sent_at": r.sent_at.isoformat() if r.sent_at else None,
            }
            for r in rows.order_by("sent_at", "pk")[:WAITING_LIMIT]
        ],
    }


def home_for(user: User, day: date, now: datetime | None = None, branch=None) -> dict:
    """Everything the home screen shows for one day, for one person.

    `view` tells the screen which shape it is drawing: "own" for a doctor's own column,
    "team" for a branch-wide day, "basic" for a role with neither appointments nor invoices.
    """
    now = now or timezone.now()
    has_appointments = can_see_appointments(user)
    # One queryset, read twice: the list and the chips can never be counted over different sets.
    day_appointments = appointments_on(user, day, branch)
    rows = list(day_appointments.order_by("start", "id")) if has_appointments else []
    counts = status_counts(day_appointments) if has_appointments else None
    pending = [a for a in rows if a.status in PENDING]
    overdue = [a for a in pending if a.status in LATE and a.start <= now]
    own = sees_own_schedule_only(user)
    money = money_on(user, day, branch)

    if own:
        # The doctor's next patient is the next visit still open. When the hour of every open visit
        # has already passed (a day nobody closed), the earliest of them is still the one they owe:
        # the screen marks it late rather than pretending the day is finished.
        upcoming = [a for a in pending if a.start >= now][:1] or pending[:1]
    else:
        upcoming = [a for a in pending if a.start >= now][:NEXT_LIMIT]

    if own and has_appointments:
        view = "own"
    elif has_appointments or money is not None:
        view = "team"
    else:
        view = "basic"

    return {
        "date": day.isoformat(),
        "today": today_cairo().isoformat(),
        "view": view,
        "scope": {
            "all_branches": bool(user.role.all_branches) and branch is None,
            "branches": [
                {"id": b.pk, "code": b.code, "name_ar": b.name_ar}
                for b in branches_for_user(user)
                if branch is None or b.pk == branch.pk
            ],
        },
        "appointments": None
        if counts is None
        else {
            # The total is the chips added up, not a separate count that could disagree with them.
            "total": sum(counts.values()),
            "by_status": counts,
            # Open visits, split by the clock: what is still ahead of them and what has already
            # gone past without being marked. "Still to come" must not include the second group.
            "pending": len(pending),
            "upcoming": len(pending) - len(overdue),
            "overdue": len(overdue),
            "patients": patients_on(user, day, branch),
            "next": [appointment_row(a) for a in upcoming],
            # The ordered list is the doctor's own column: nobody else draws every visit of the
            # day on this screen.
            "rows": [appointment_row(a) for a in rows] if own else [],
        },
        "money": money,
        "branches": branch_rows(user, day, branch),
        "approvals_waiting": approvals_waiting(user),
    }
