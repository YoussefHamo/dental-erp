"""CRM reads. Branch scoping lives in core.selectors and is applied here, nowhere else."""

from __future__ import annotations

from datetime import date

from django.db.models import Count, QuerySet
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services.schedule import CAIRO, day_bounds
from apps.core.models import Branch, User
from apps.core.selectors import allowed_branch_ids, for_user
from apps.crm.models import Complaint, ComplaintStatus, ContactLog


def branch_for_crm(user: User, branch_id: int | None) -> Branch | None:
    """The branch a CRM record belongs to: the one asked for, if the caller works there.

    A branch the caller does not work in is not found, the same answer an invoice from another
    branch gets. With no branch asked for, a caller who works in exactly one gets that one.
    """
    allowed = allowed_branch_ids(user)
    if branch_id is None:
        if len(allowed) != 1:
            return None
        branch_id = next(iter(allowed))
    if branch_id not in allowed:
        return None
    return Branch.objects.filter(pk=branch_id).first()


def contacts_for_user(user: User) -> QuerySet[ContactLog]:
    return for_user(
        ContactLog.objects.select_related("patient", "branch", "created_by", "appointment"),
        user,
    )


def complaints_for_user(user: User) -> QuerySet[Complaint]:
    return for_user(
        Complaint.objects.select_related("patient", "branch", "opened_by", "handled_by"), user
    )


def open_complaints_for_user(user: User) -> QuerySet[Complaint]:
    """The queue: open complaints, oldest first, to everyone in the branch."""
    return complaints_for_user(user).filter(status=ComplaintStatus.OPEN)


def today_in_cairo() -> date:
    """The day the desk is working: the Cairo calendar day, never the server's UTC one."""
    return timezone.now().astimezone(CAIRO).date()


def contacts_on(user: User, branch: Branch, day: date) -> QuerySet[ContactLog]:
    """One branch's contacts for one Cairo day.

    created_at is stored in UTC, so the day is an instant pair and not a date comparison: a contact
    logged at 00:30 Cairo belongs to that Cairo day, and comparing dates would file it under
    yesterday. The same window billing uses (apps.appointments.services.schedule.day_bounds).
    """
    first, last = day_bounds(day)
    return contacts_for_user(user).filter(branch=branch, created_at__gte=first, created_at__lt=last)


def today_summary(user: User, branch: Branch, day: date) -> dict:
    """The whole report: today's contacts per person per channel, bookings that came through the
    CRM, and the open complaints. Three counts, no more (docs/spec/crm.md)."""
    contacts = contacts_on(user, branch, day)
    per_staff = list(
        contacts.values("created_by_id", "created_by__full_name", "channel")
        .annotate(count=Count("id"))
        .order_by("created_by__full_name", "channel")
    )
    # Bookings that came through the CRM, counted on the Cairo day the booking was made, not the day
    # of the visit: the call centre books days and weeks ahead, so counting visit dates would put
    # today's work on a day nobody did it, and show zero on the day they did.
    first, last = day_bounds(day)
    bookings = Appointment.objects.filter(
        branch=branch, created_at__gte=first, created_at__lt=last
    ).exclude(source="")
    return {
        "date": day.isoformat(),
        "branch": {"id": branch.pk, "code": branch.code},
        "contacts": [
            {
                "staff": None
                if row["created_by_id"] is None
                else {"id": row["created_by_id"], "full_name": row["created_by__full_name"]},
                "channel": row["channel"],
                "count": row["count"],
            }
            for row in per_staff
        ],
        "bookings": {
            "count": bookings.count(),
            "call_centre": bookings.filter(source="call_centre").count(),
            "moderation": bookings.filter(source="moderation").count(),
        },
        "open_complaints": open_complaints_for_user(user).filter(branch=branch).count(),
    }
