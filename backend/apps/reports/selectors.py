"""Report numbers for a period, read from the rows that already hold them.

Spec 04: a completed procedure is the only source of the numbers. So revenue is summed over
`ToothEntry` rows frozen at completion (gross, discount, the patient's share and the company's),
collected comes from `Payment` rows, outstanding from `invoice_money` (the invoice screen's own
arithmetic), what companies owe from `ClaimBatch`, and the no-show rate from `Appointment` rows.
Nothing here is stored, and no figure is recomputed by a second formula.
"""

from __future__ import annotations

from datetime import date, datetime

from django.db.models import Count, Q, Sum

from apps.appointments.models import Status
from apps.appointments.selectors import appointments_for_user
from apps.appointments.services.schedule import day_bounds
from apps.billing.models import (
    AdvanceUse,
    InvoiceLine,
    InvoiceStatus,
    LineKind,
    Payment,
    PaymentKind,
    PaymentMethod,
)
from apps.billing.selectors import invoice_money, invoices_for_user, payments_for_user
from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.models import Branch, User
from apps.core.permissions_registry import P
from apps.core.selectors import branches_for_user, for_user
from apps.insurance.models import ClaimBatch

# The five figures every revenue row carries. `procedures` is a count; the rest are piastres.
SUMS = {
    "procedures": Count("id"),
    "gross_pt": Sum("gross_pt"),
    "discount_pt": Sum("discount_pt"),
    "patient_pt": Sum("patient_share_pt"),
    "company_pt": Sum("company_share_pt"),
}
ZERO = {"procedures": 0, "gross_pt": 0, "discount_pt": 0, "patient_pt": 0, "company_pt": 0}


def period_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """The half-open instant range the period covers, on the centre's clock."""
    first, _ = day_bounds(start)
    _, last = day_bounds(end)
    return first, last


def first_of_month(day: date) -> date:
    return date(day.year, day.month, 1)


def can_see_receivables(user: User) -> bool:
    """What companies owe is the claims module's money, not a branch's: only a role that may
    read claims sees it, so a branch manager cannot read the centre's contracted revenue."""
    return user.has_permission_code(P.CLAIMS_READ)


def completed_in(user: User, start: date, end: date, branch: Branch | None = None):
    """Procedures completed inside the period, in the branches the user may see - or in the one
    branch the screen is showing, when it is showing a branch.

    Completion is `priced_at`, the stamp the freeze writes and an undo clears - the same field
    the claims service scopes a month by, so a procedure belongs to one period only.
    """
    first, last = period_bounds(start, end)
    rows = for_user(
        ToothEntry.objects.filter(
            status=ProcedureStatus.COMPLETED,
            is_deleted=False,
            priced_at__gte=first,
            priced_at__lt=last,
        ),
        user,
    )
    return rows.filter(branch=branch) if branch is not None else rows


def _figures(row: dict) -> dict:
    return {key: row.get(key) or 0 for key in ZERO}


def revenue_by_branch(user: User, start: date, end: date, branch: Branch | None = None) -> list[dict]:
    """One row per branch the user may see, the busiest first. A branch with nothing completed
    in the period stays with zeros rather than vanishing. Scoped to one branch, it is one row."""
    branches = branches_for_user(user)
    if branch is not None:
        branches = branches.filter(pk=branch.pk)
    rows = {b.pk: {"key": b.pk, "code": b.code, "name": b.name_ar, **ZERO} for b in branches}
    for row in completed_in(user, start, end, branch).values("branch_id").annotate(**SUMS):
        target = rows.get(row["branch_id"])
        if target is not None:
            target.update(_figures(row))
    return sorted(rows.values(), key=lambda r: (-r["gross_pt"], r["code"]))


def revenue_by_doctor(user: User, start: date, end: date, branch: Branch | None = None) -> list[dict]:
    """The doctor who completed the procedure carries its money (MONEY-RULES 27): `completed_by`
    first, and `doctor` only while a row has no completer."""
    groups = list(
        completed_in(user, start, end, branch)
        .values("completed_by_id", "doctor_id")
        .annotate(**SUMS)
    )
    merged: dict[int, dict] = {}
    for group in groups:
        who = group["completed_by_id"] or group["doctor_id"]
        if who is None:
            continue
        row = merged.setdefault(who, {"key": who, **ZERO})
        for key, value in _figures(group).items():
            row[key] += value
    names = dict(User.objects.filter(pk__in=merged).values_list("pk", "full_name"))
    for row in merged.values():
        row["name"] = names.get(row["key"], "")
    return sorted(merged.values(), key=lambda r: (-r["gross_pt"], r["name"]))


def revenue_by_procedure(user: User, start: date, end: date, branch: Branch | None = None) -> list[dict]:
    """What each procedure earned in the period, biggest first."""
    groups = list(
        completed_in(user, start, end, branch)
        .values("procedure_type_id", "procedure_type__name_ar")
        .annotate(**SUMS)
    )
    rows = [
        {
            "key": group["procedure_type_id"],
            "name": group["procedure_type__name_ar"],
            **_figures(group),
        }
        for group in groups
    ]
    return sorted(rows, key=lambda r: (-r["gross_pt"], r["name"]))


def money_in_period(user: User, start: date, end: date, branch: Branch | None = None) -> dict:
    """What came in during the period, and what the period's issued invoices still owe.

    Same shape and same sources as the shift and invoice screens: `collected` is payments minus
    refunds, `cash` is the cash part of it, `outstanding` is the remaining on the invoices issued
    inside the period. An older invoice paid now shows in `collected` and not in `outstanding`.
    """
    first, last = period_bounds(start, end)
    payments = payments_for_user(user)
    invoices = invoices_for_user(user)
    if branch is not None:
        payments = payments.filter(branch=branch)
        invoices = invoices.filter(branch=branch)
    totals = (
        payments
        .filter(received_at__gte=first, received_at__lt=last)
        .aggregate(
            paid=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT)),
            refunded=Sum("amount_pt", filter=Q(kind=PaymentKind.REFUND)),
            cash=Sum(
                "amount_pt",
                filter=Q(kind=PaymentKind.PAYMENT, method=PaymentMethod.CASH),
            ),
        )
    )
    issued = list(
        invoices.filter(
            status=InvoiceStatus.ISSUED, invoice_date__gte=start, invoice_date__lte=end
        )
    )
    return {
        "collected_pt": (totals["paid"] or 0) - (totals["refunded"] or 0),
        "cash_pt": totals["cash"] or 0,
        "refunded_pt": totals["refunded"] or 0,
        "outstanding_pt": sum(invoice_money(inv)["remaining_pt"] for inv in issued),
        "invoices_issued": len(issued),
    }


def invoice_bridge(user: User, start: date, end: date, branch: Branch | None = None) -> dict:
    """The line that lets a reader walk from the revenue block to the invoices.

    Four figures that add up by construction: what the period's issued invoices bill is what was
    paid on them, plus the advances used on them, plus what is still owed. And the billed work
    split into lines a completed procedure stands behind and lines it does not, with the
    completed work no issued invoice stands behind beside it.
    """
    issued_in_scope = invoices_for_user(user)
    if branch is not None:
        issued_in_scope = issued_in_scope.filter(branch=branch)
    invoices = list(
        issued_in_scope.filter(
            status=InvoiceStatus.ISSUED, invoice_date__gte=start, invoice_date__lte=end
        )
    )
    ids = [inv.pk for inv in invoices]
    invoiced_pt = sum(inv.total_pt for inv in invoices)
    outstanding_pt = sum(invoice_money(inv)["remaining_pt"] for inv in invoices)
    money = Payment.objects.filter(invoice_id__in=ids).aggregate(
        paid=Sum("amount_pt", filter=Q(kind=PaymentKind.PAYMENT)),
        refunded=Sum("amount_pt", filter=Q(kind=PaymentKind.REFUND)),
    )
    paid_pt = (money["paid"] or 0) - (money["refunded"] or 0)
    advance_pt = (
        AdvanceUse.objects.filter(invoice_id__in=ids).aggregate(total=Sum("amount_pt"))["total"]
        or 0
    )
    # Dedupe by line identity, never by amount: `.distinct().values_list("total_pt")` applies SQL
    # DISTINCT to that one column, so every line with the same total collapsed into one and 46,400
    # of backed work reported as 2,600 (reviewer, 6 Dec). A line can match several completed
    # entries, which is why the join needs collapsing at all - the id is what makes it one line.
    backed_lines = (
        InvoiceLine.objects.filter(
            invoice_id__in=ids,
            kind=LineKind.CHARGE,
            is_deleted=False,
            chart_entries__status=ProcedureStatus.COMPLETED,
            chart_entries__is_deleted=False,
        )
        .values_list("id", "total_pt")
        .distinct()
    )
    backed_pt = sum(total_pt for _id, total_pt in backed_lines)
    # The third line: completed work with no issued invoice behind it. A draft counts here - the
    # charge exists, the invoice does not - so discarding a draft moves the procedure from "in a
    # draft" to "in no invoice at all" without ever making the money look billed (Youssef, 5 Dec).
    completed = completed_in(user, start, end, branch)
    behind_issued = completed.filter(
        invoice_line__isnull=False,
        invoice_line__is_deleted=False,
        invoice_line__invoice__status=InvoiceStatus.ISSUED,
        invoice_line__invoice__is_deleted=False,
    )
    unissued = completed.exclude(pk__in=behind_issued.values("pk"))
    return {
        "invoices": len(invoices),
        "invoiced_pt": invoiced_pt,
        "paid_pt": paid_pt,
        "advance_pt": advance_pt,
        "outstanding_pt": outstanding_pt,
        "backed_pt": backed_pt,
        "unbacked_pt": invoiced_pt - backed_pt,
        "completed_unissued_pt": sum(entry.gross_pt or 0 for entry in unissued),
        "completed_unissued": unissued.count(),
    }


def receivables_in_period(user: User, start: date, end: date) -> dict | None:
    """What the companies owe for the period's months: claimed minus settled, per company.

    None when the user may not read claims, so the screen says the block is not theirs to see
    rather than drawing a zero that reads as "nothing is owed".
    """
    if not can_see_receivables(user):
        return None
    batches = ClaimBatch.objects.filter(
        is_deleted=False, month__gte=first_of_month(start), month__lte=end
    ).select_related("company")
    rows = {}
    for batch in batches:
        row = rows.setdefault(
            batch.company_id,
            {"key": batch.company_id, "name": batch.company.name_ar, "claimed_pt": 0, "paid_pt": 0},
        )
        row["claimed_pt"] += batch.claimed_pt
        row["paid_pt"] += batch.paid_pt
    for row in rows.values():
        row["due_pt"] = row["claimed_pt"] - row["paid_pt"]
    return {
        "claimed_pt": sum(r["claimed_pt"] for r in rows.values()),
        "paid_pt": sum(r["paid_pt"] for r in rows.values()),
        "due_pt": sum(r["due_pt"] for r in rows.values()),
        "companies": sorted(rows.values(), key=lambda r: (-r["due_pt"], r["name"])),
    }


def attendance_in_period(user: User, start: date, end: date, branch: Branch | None = None) -> dict:
    """How many visits came, how many did not, and the no-show rate over the visits that were
    meant to happen: done plus no-shows. A cancelled or postponed visit is neither."""
    first, last = period_bounds(start, end)
    visits = appointments_for_user(user).filter(start__gte=first, start__lt=last)
    if branch is not None:
        visits = visits.filter(branch=branch)
    counts = {s.value: 0 for s in Status}
    for row in visits.values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    seen = counts[Status.DONE.value]
    missed = counts[Status.NOSHOW.value]
    meant = seen + missed
    return {
        "by_status": counts,
        "seen": seen,
        "missed": missed,
        "no_show_bp": round(missed * 10000 / meant) if meant else None,
    }


def report_for(user: User, start: date, end: date, branch: Branch | None = None) -> dict:
    """Every block the reports screen draws, for one period and one person.

    With a branch, every block is that branch's: the same figures a single-branch account would
    read. Without one, the centre - every branch the person may see, which for an owner is all of
    them (Main, 6 Dec: the screen claimed to be a branch report while showing all branches).
    """
    branches = branches_for_user(user)
    if branch is not None:
        branches = branches.filter(pk=branch.pk)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "scope": {
            "all_branches": bool(user.role.all_branches) and branch is None,
            "branches": [{"id": b.pk, "code": b.code, "name_ar": b.name_ar} for b in branches],
        },
        "money": money_in_period(user, start, end, branch),
        "bridge": invoice_bridge(user, start, end, branch),
        "by_branch": revenue_by_branch(user, start, end, branch),
        "by_doctor": revenue_by_doctor(user, start, end, branch),
        "by_procedure": revenue_by_procedure(user, start, end, branch),
        "receivables": receivables_in_period(user, start, end),
        "attendance": attendance_in_period(user, start, end, branch),
    }
