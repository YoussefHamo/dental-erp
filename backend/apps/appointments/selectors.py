from __future__ import annotations

from datetime import date

from django.db.models import QuerySet

from apps.appointments.models import (
    Appointment,
    AppointmentSlot,
    BranchHours,
    WaitlistEntry,
    WaitlistStatus,
)
from apps.appointments.services.schedule import CAIRO, day_bounds, hours_on
from apps.appointments.services.settings import branch_window, enabled_durations
from apps.core.models import Branch, User
from apps.core.permissions_registry import P
from apps.core.selectors import allowed_branch_ids, for_user


def appointments_for_user(user: User) -> QuerySet[Appointment]:
    """The user's branches; a doctor (no booking right) sees only their own schedule."""
    qs = for_user(Appointment.objects.select_related("patient", "doctor", "branch"), user)
    if not user.has_permission_code(P.APPOINTMENTS_WRITE):
        qs = qs.filter(doctor=user)
    return qs


def appointments_of_patient(
    user: User, patient_id: int, limit: int
) -> tuple[int, list[Appointment]]:
    """A patient's visits, newest first, inside the user's branches (and a doctor's own list).
    Returns the total too, so a long history is never cut off without saying so."""
    qs = appointments_for_user(user).filter(patient_id=patient_id).order_by("-start")
    return qs.count(), list(qs[:limit])


def waitlist_for_user(user: User) -> QuerySet[WaitlistEntry]:
    return for_user(WaitlistEntry.objects.select_related("patient", "branch"), user)


def branch_for_schedule(user: User, branch_id: int | None) -> Branch | None:
    allowed = allowed_branch_ids(user)
    if branch_id is None:
        if len(allowed) != 1:
            return None
        branch_id = next(iter(allowed))
    if branch_id not in allowed:
        return None
    return Branch.objects.filter(pk=branch_id).first()


def doctors_of(branch: Branch, user: User) -> QuerySet[User]:
    qs = (
        User.objects.filter(is_active=True, role__code="doctor", branches__id=branch.pk)
        .distinct()
        .order_by("full_name")
    )
    if not user.has_permission_code(P.APPOINTMENTS_WRITE):
        qs = qs.filter(pk=user.pk)
    return qs


def day_schedule(user: User, branch: Branch, day: date, counter=None) -> dict:
    """One day in one branch, narrowed to a counter's clinics when one is given.

    A counter is display organisation: it decides which columns the day view draws, never what can
    be booked. A doctor whose clinic that day is not in the counter is not in the view, and neither
    are the visits of the doctors left out, so the counts match the columns on screen.
    """
    start, end = day_bounds(day)
    doctors = list(doctors_of(branch, user))
    appts = list(
        appointments_for_user(user)
        .filter(branch=branch, start__gte=start, start__lt=end)
        .order_by("start", "id")
    )
    waiting = (
        waitlist_for_user(user)
        .filter(branch=branch, date=day, status=WaitlistStatus.WAITING)
        .order_by("created_at", "id")
    )
    pairs = [(d, hours_on(d.pk, branch.pk, day)) for d in doctors]
    if counter is not None:
        wanted = set(counter.rows.values_list("clinic_id", flat=True))
        pairs = [(d, h) for d, h in pairs if h is not None and h.get("clinic") in wanted]
        visible = {d.pk for d, _ in pairs}
        appts = [a for a in appts if a.doctor_id in visible]
    # Real occupancy for doctor + day, from the same rows the unique (doctor, slot_start) key
    # guards, and across every branch: a doctor cannot be in two places at once, so a time taken
    # in one branch must not be offered in another (reviewer, 6 Dec: booking in Miami offered a
    # time the doctor already had in Samouha). Times only - never a patient, a reason or money.
    busy: dict[int, list[str]] = {d.pk: [] for d, _ in pairs}
    if busy:
        rows = (
            AppointmentSlot.objects.filter(
                doctor_id__in=list(busy), slot_start__gte=start, slot_start__lt=end
            )
            .order_by("slot_start")
            .values_list("doctor_id", "slot_start")
        )
        for doctor_id, slot_start in rows:
            busy.setdefault(doctor_id, []).append(slot_start.astimezone(CAIRO).strftime("%H:%M"))
    can_see_list = user.has_permission_code(P.APPOINTMENTS_WRITE)
    return {
        # The hours the branch itself trades on that weekday: the calendar draws the day from
        # these, not from a fixed 9-to-11 grid. None means the branch is shut that day.
        "window": branch_window(branch.pk, day.weekday()),
        "hours_default": not BranchHours.objects.filter(
            branch_id=branch.pk, is_deleted=False
        ).exists(),
        "durations": enabled_durations(branch.pk),
        "doctors": pairs,
        "counter": counter,
        "appointments": appts,
        "busy": busy,
        "waiting_count": waiting.count(),
        "waiting": list(waiting) if can_see_list else [],
    }
