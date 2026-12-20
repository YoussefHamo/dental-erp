"""Cairo-timezone aware read selectors for schedule, waitlist, and branch settings."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from apps.appointments.models import (
    RELEASED_STATUSES,
    Appointment,
    BranchHours,
    Clinic,
    DoctorSchedule,
    WaitlistEntry,
    WaitlistStatus,
)
from apps.core.errors import NotFoundInBranch
from apps.core.models import RoleCode, User
from apps.core.permissions import require_branch_access

CAIRO_TZ = ZoneInfo("Africa/Cairo")


def cairo_day_bounds(day: date) -> tuple[datetime, datetime]:
    """Exact DST-safe [start_utc, end_utc) instant pair for one Africa/Cairo calendar day."""
    start_local = datetime.combine(day, time(0, 0), tzinfo=CAIRO_TZ)
    next_local = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=CAIRO_TZ)
    return start_local.astimezone(UTC), next_local.astimezone(UTC)


def get_appointment_in_branch(*, user: User, appointment_id: int) -> Appointment:
    allowed = user.allowed_branch_ids()
    appt = (
        Appointment.objects.select_related("branch", "patient", "doctor", "clinic")
        .filter(pk=appointment_id, branch_id__in=allowed)
        .first()
    )
    if appt is None:
        raise NotFoundInBranch("الموعد غير موجود", code="appointment_not_found")
    return appt


def get_waitlist_entry_in_branch(*, user: User, entry_id: int) -> WaitlistEntry:
    allowed = user.allowed_branch_ids()
    entry = (
        WaitlistEntry.objects.select_related("branch", "patient", "doctor")
        .filter(pk=entry_id, branch_id__in=allowed)
        .first()
    )
    if entry is None:
        raise NotFoundInBranch("عنصر قائمة الانتظار غير موجود", code="waitlist_not_found")
    return entry


def get_day_schedule(*, user: User, branch_id: int, day: date) -> dict:
    branch = require_branch_access(user, branch_id)
    start_utc, end_utc = cairo_day_bounds(day)
    weekday = day.weekday()

    hours = BranchHours.objects.filter(branch=branch, weekday=weekday).first()
    clinics = list(
        Clinic.objects.filter(branch=branch, is_active=True).order_by("display_order", "name")
    )
    doctors = list(
        User.objects.filter(is_active=True, role=RoleCode.DOCTOR, branches=branch).order_by(
            "full_name", "id"
        )
    )
    schedules = {
        s.doctor_id: s
        for s in DoctorSchedule.objects.filter(branch=branch, weekday=weekday).select_related(
            "clinic"
        )
    }
    appointments = list(
        Appointment.objects.filter(branch=branch, starts_at__gte=start_utc, starts_at__lt=end_utc)
        .select_related("patient", "doctor", "clinic")
        .order_by("starts_at", "id")
    )
    waitlist = list(
        WaitlistEntry.objects.filter(branch=branch, wait_date=day, status=WaitlistStatus.WAITING)
        .select_related("patient", "doctor")
        .order_by("created_at", "id")
    )
    freed_slots_count = sum(1 for a in appointments if a.status in RELEASED_STATUSES)

    return {
        "branch": branch,
        "date": day,
        "branch_hours": hours,
        "clinics": clinics,
        "doctors": [{"doctor": doc, "schedule": schedules.get(doc.pk)} for doc in doctors],
        "appointments": appointments,
        "waitlist": [{"entry": item, "position": idx + 1} for idx, item in enumerate(waitlist)],
        "freed_slots_count": freed_slots_count,
    }


def get_branch_settings(*, user: User, branch_id: int) -> dict:
    branch = require_branch_access(user, branch_id)
    hours = {h.weekday: h for h in BranchHours.objects.filter(branch=branch)}
    clinics = list(Clinic.objects.filter(branch=branch).order_by("display_order", "name", "id"))
    doctors = list(
        User.objects.filter(is_active=True, role=RoleCode.DOCTOR, branches=branch).order_by(
            "full_name", "id"
        )
    )
    schedules = list(
        DoctorSchedule.objects.filter(branch=branch)
        .select_related("doctor", "clinic")
        .order_by("doctor__full_name", "weekday")
    )
    return {
        "branch": branch,
        "branch_hours": [hours.get(day) for day in range(7)],
        "clinics": clinics,
        "doctors": doctors,
        "doctor_schedules": schedules,
    }
