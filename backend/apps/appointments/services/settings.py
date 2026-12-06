"""Appointment settings: the branch's hours, its clinics and durations, and a doctor's hours.

Spec 05: the owner sets the branch's working hours, how many clinics it runs, the booking
durations, and each doctor's clinic day. Everything here validates against the thing it constrains,
so a saved setting is one the calendar can honour: a doctor's hours sit inside the branch's hours,
a doctor's clinic number sits inside the branch's clinic count, and a duration is one of the six
the spec names. Shrinking hours is refused while a live appointment would fall outside the new
window, because a booking that the calendar can no longer place is a silent break.
"""

from __future__ import annotations

from datetime import time

from django.db import transaction
from django.utils import timezone

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    DAY_MINUTES,
    Appointment,
    BranchHours,
    BranchSettings,
    Clinic,
    DoctorException,
    DoctorHours,
    Status,
    close_minutes,
    minutes_text,
    open_minutes,
)
from apps.appointments.services.schedule import to_local
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, Branch, User
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit

# The bookable day runs from midnight to midnight; the branch's own week narrows it. A closing
# time of 00:00 means midnight at the end of that day, never the start of it (close_minutes).
DAY_OPEN = time(0, 0)
DAY_CLOSE = time(0, 0)
# Appointments that still own a slot in the calendar. Done, no-show and cancelled do not.
LIVE_STATUSES = (Status.BOOKED, Status.CONFIRMED, Status.ARRIVED, Status.PROGRESS, Status.POSTPONED)
# A field the request did not mention at all, as opposed to one it sent as null. Leaving the clinic
# out keeps the clinic a day already sits in; sending null takes it away.
UNSET = object()


def _branch_for(user: User, branch_id: int) -> Branch:
    if branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    branch = Branch.objects.filter(pk=branch_id, is_deleted=False).first()
    if branch is None:
        raise NotFoundInBranch("Not found.")
    return branch


def _picked_clinic(branch: Branch, row: dict, was_clinic: int | None, was_number: int | None):
    """Which clinic row a day points at after this save.

    A request that names a clinic (`clinic`) gets that clinic, checked against the branch. A request
    that never mentions the key is a screen that does not know about clinics yet: the day keeps the
    clinic it already had, unless the legacy number itself changed, because then the old link no
    longer describes the day. An explicit null takes the clinic away.
    """
    if "clinic" not in row:
        return was_clinic if row.get("clinic_number") == was_number else None
    raw = row.get("clinic")
    if raw is None:
        return None
    clinic = Clinic.all_objects.filter(pk=raw, branch_id=branch.pk).first()
    if clinic is None or clinic.is_deleted:
        raise ValidationFailed(
            "العيادة دي مش في الفرع.",
            code="clinic_not_in_branch",
            field_errors={"clinic": [str(raw)]},
        )
    return clinic.pk


def branch_window(branch_id: int, weekday: int) -> tuple[int, int] | None:
    """The branch's hours on a weekday as minutes since midnight. None means it is shut that day.

    Minutes rather than times, because a closing time of 00:00 closes the day at midnight and no
    caller should have to remember that. A branch with no rows at all is open around the clock, so
    a fresh install is not closed for business.
    """
    rows = BranchHours.objects.filter(branch_id=branch_id, is_deleted=False)
    if not rows.exists():
        return 0, DAY_MINUTES
    row = rows.filter(weekday=weekday).first()
    return (open_minutes(row.open_time), close_minutes(row.close_time)) if row is not None else None


def branch_hours(branch_id: int) -> list[dict]:
    rows = {
        row.weekday: row
        for row in BranchHours.objects.filter(branch_id=branch_id, is_deleted=False)
    }
    if not rows:
        return [
            {"weekday": day, "open_time": DAY_OPEN, "close_time": DAY_CLOSE, "is_default": True}
            for day in range(7)
        ]
    return [
        {
            "weekday": day,
            "open_time": rows[day].open_time if day in rows else None,
            "close_time": rows[day].close_time if day in rows else None,
            "is_default": False,
        }
        for day in range(7)
    ]


def settings_for(branch_id: int) -> BranchSettings:
    obj, _ = BranchSettings.objects.get_or_create(
        branch_id=branch_id, defaults={"slot_durations": list(ALLOWED_DURATIONS)}
    )
    if not obj.slot_durations:
        obj.slot_durations = list(ALLOWED_DURATIONS)
        obj.save(update_fields=["slot_durations"])
    return obj


def enabled_durations(branch_id: int) -> list[int]:
    """The lengths this branch books (spec 05: booking durations are a branch setting).

    Always a subset of ALLOWED_DURATIONS and always containing 15, because set_branch_settings
    keeps the grid length on: the calendar aligns every slot to it.
    """
    return list(settings_for(branch_id).slot_durations) or list(ALLOWED_DURATIONS)


def require_enabled_duration(branch_id: int, minutes: int, branch_name: str = "") -> None:
    """Refuse a visit whose length the branch does not book.

    The stored setting used to be decoration: a branch could save [15, 30] and still be handed a
    45 minute visit. This is the read that makes it bite, and it names the branch and the lengths
    it does book so the person can pick one.
    """
    allowed = enabled_durations(branch_id)
    if minutes in allowed:
        return
    lengths = "، ".join(str(d) for d in allowed)
    raise ValidationFailed(
        f"{branch_name or 'This branch'} does not book {minutes} minute visits. "
        f"Book one of {lengths} minutes.",
        field_errors={"end": [f"{minutes} is not one of {lengths}."]},
        code="duration_not_enabled",
        details={"branch": branch_id, "minutes": minutes, "allowed": allowed},
    )


def _appointments_outside(
    doctor_id: int, branch_id: int, weekday: int, start: int, end: int
):
    """Live appointments of a doctor on that weekday whose visit no longer fits the window.

    The window is minutes since midnight, the same units as branch_window, so a visit at 23:45 is
    inside a day that closes at midnight (1440) and outside one that closes at 23:00.
    """
    now = timezone.now()
    rows = (
        Appointment.objects.filter(
            doctor_id=doctor_id,
            branch_id=branch_id,
            status__in=LIVE_STATUSES,
            start__gte=now,
        )
        .select_related("patient")
        .order_by("start")
    )
    out = []
    for row in rows:
        local = to_local(row.start)  # the centre's clock: hours are wall-clock in Africa/Cairo
        if local.weekday() != weekday:
            continue
        if local.hour * 60 + local.minute < start or local.hour * 60 + local.minute >= end:
            out.append(row)
    return out


def _outside_message(appointments: list) -> str:
    """Name the appointment that is blocking the save, with its patient and its time.

    "An appointment is booked outside those hours" leaves the person hunting a calendar for it,
    so the refusal carries the first one by name and the count of the rest.
    """
    first = appointments[0]
    local = to_local(first.start)  # the centre's clock, not the server's UTC
    # 12-hour with the letters AM and PM, the same way every screen shows a time.
    when = local.strftime("%d %B %Y %-I:%M %p")
    name = first.patient.full_name if first.patient_id else ""
    more = len(appointments) - 1
    tail = f" (and {more} more)" if more else ""
    return f"{name}'s appointment on {when} falls outside those hours{tail}."


@transaction.atomic
def set_branch_hours(*, user: User, branch_id: int, days: list[dict], ip: str | None = None):
    """Replace a branch's week. A weekday left out is a day the branch is shut."""
    branch = _branch_for(user, branch_id)
    seen: set[int] = set()
    cleaned = []
    for row in days:
        weekday = int(row["weekday"])
        if weekday < 0 or weekday > 6:
            raise ValidationFailed(
                "Unknown weekday.", code="bad_weekday", field_errors={"days": [str(weekday)]}
            )
        if weekday in seen:
            raise ValidationFailed(
                "A weekday is set once.",
                code="duplicate_weekday",
                field_errors={"days": [str(weekday)]},
            )
        seen.add(weekday)
        start, end = row["open_time"], row["close_time"]
        start_min, end_min = open_minutes(start), close_minutes(end)
        # Any quarter of the day is a legal opening or closing time now: the centre sets its own
        # hours (spec 05). What is still refused is a day that closes before it opens, which would
        # be a branch trading past midnight.
        if end_min <= start_min:
            raise ValidationFailed(
                "Closing is after opening. A branch that trades past midnight is not supported yet.",
                code="hours_order",
                field_errors={"days": [f"{weekday}: {start}-{end}"]},
            )
        cleaned.append({"weekday": weekday, "open_time": start, "close_time": end})
    # A doctor's pattern must still fit the new week, and no live appointment may fall outside it.
    for row in cleaned:
        for hours in DoctorHours.objects.filter(
            branch_id=branch.pk, weekday=row["weekday"], is_deleted=False
        ).select_related("doctor"):
            if (
                open_minutes(hours.start_time) < open_minutes(row["open_time"])
                or close_minutes(hours.end_time) > close_minutes(row["close_time"])
            ):
                raise InvariantViolation(
                    f"{hours.doctor.full_name}'s hours no longer fit the branch on that day.",
                    code="doctor_hours_outside_branch",
                    details={"doctor": hours.doctor_id, "weekday": row["weekday"]},
                )
    for row in cleaned:
        for doctor_id in (
            DoctorHours.objects.filter(
                branch_id=branch.pk, weekday=row["weekday"], is_deleted=False
            )
            .values_list("doctor_id", flat=True)
            .distinct()
        ):
            outside = _appointments_outside(
                doctor_id,
                branch.pk,
                row["weekday"],
                open_minutes(row["open_time"]),
                close_minutes(row["close_time"]),
            )
            if outside:
                raise InvariantViolation(
                    _outside_message(outside),
                    code="appointments_outside_hours",
                    details={
                        "doctor": doctor_id,
                        "count": len(outside),
                        "first": outside[0].pk,
                        "patient": outside[0].patient.full_name,
                        "start": outside[0].start.isoformat(),
                    },
                )
    before = [
        {"weekday": r.weekday, "open": str(r.open_time), "close": str(r.close_time)}
        for r in BranchHours.objects.filter(branch_id=branch.pk, is_deleted=False)
    ]
    for old in BranchHours.objects.filter(branch_id=branch.pk):
        old.delete()
    for row in cleaned:
        BranchHours.objects.create(
            branch=branch,
            weekday=row["weekday"],
            open_time=row["open_time"],
            close_time=row["close_time"],
            created_by=user,
        )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="appointments.branch_hours",
        object_id=branch.pk,
        before={"days": before},
        after={
            "days": [
                {
                    "weekday": r["weekday"],
                    "open": str(r["open_time"]),
                    "close": str(r["close_time"]),
                }
                for r in cleaned
            ]
        },
        ip=ip,
    )
    return branch_hours(branch.pk)


@transaction.atomic
def set_branch_settings(
    *,
    user: User,
    branch_id: int,
    clinics_count: int,
    slot_durations: list[int],
    ip: str | None = None,
):
    branch = _branch_for(user, branch_id)
    if clinics_count < 1 or clinics_count > 40:
        raise ValidationFailed(
            "A branch runs between 1 and 40 clinics.",
            code="clinics_out_of_range",
            field_errors={"clinics_count": ["1 to 40"]},
        )
    wanted = sorted(dict.fromkeys(int(d) for d in slot_durations))
    if not wanted or any(d not in ALLOWED_DURATIONS for d in wanted):
        raise ValidationFailed(
            "A duration is one of the six the spec names.",
            code="bad_duration",
            field_errors={"slot_durations": [str(d) for d in wanted]},
        )
    if ALLOWED_DURATIONS[0] not in wanted:
        raise ValidationFailed(
            "The 15 minute grid stays on: it is what slots are aligned to.",
            code="grid_duration_required",
            field_errors={"slot_durations": ["15"]},
        )
    above = (
        DoctorHours.objects.filter(
            branch_id=branch.pk, clinic_number__gt=clinics_count, is_deleted=False
        )
        .select_related("doctor")
        .first()
    )
    if above is not None:
        raise InvariantViolation(
            f"{above.doctor.full_name} sits in clinic {above.clinic_number}, above the new count.",
            code="clinic_number_above_count",
            details={"doctor": above.doctor_id, "clinic_number": above.clinic_number},
        )
    obj = settings_for(branch.pk)
    before = {"clinics_count": obj.clinics_count, "slot_durations": obj.slot_durations}
    obj.clinics_count = clinics_count
    obj.slot_durations = wanted
    obj.save(update_fields=["clinics_count", "slot_durations", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="appointments.branch_settings",
        object_id=branch.pk,
        before=before,
        after={"clinics_count": clinics_count, "slot_durations": wanted},
        ip=ip,
    )
    return obj


@transaction.atomic
def set_doctor_hours(
    *, user: User, doctor_id: int, branch_id: int, days: list[dict], ip: str | None = None
):
    """Replace one doctor's usual week in one branch."""
    branch = _branch_for(user, branch_id)
    doctor = User.objects.filter(pk=doctor_id, is_active=True).select_related("role").first()
    if doctor is None:
        raise NotFoundInBranch("Not found.")
    conf = settings_for(branch.pk)
    # What the week says now, by weekday: a save that does not mention the clinic keeps the link the
    # day already had, so saving an untouched week never moves a doctor off their counter.
    previous = {
        r.weekday: r
        for r in DoctorHours.objects.filter(doctor_id=doctor.pk, branch_id=branch.pk)
    }
    seen: set[int] = set()
    cleaned = []
    for row in days:
        weekday = int(row["weekday"])
        if weekday < 0 or weekday > 6:
            raise ValidationFailed(
                "Unknown weekday.", code="bad_weekday", field_errors={"days": [str(weekday)]}
            )
        if weekday in seen:
            raise ValidationFailed(
                "A weekday is set once.",
                code="duplicate_weekday",
                field_errors={"days": [str(weekday)]},
            )
        seen.add(weekday)
        window = branch_window(branch.pk, weekday)
        if window is None:
            raise InvariantViolation(
                "The branch is shut that day.",
                code="branch_closed_that_day",
                details={"weekday": weekday},
            )
        start, end = row["start_time"], row["end_time"]
        start_min, end_min = open_minutes(start), close_minutes(end)
        if start_min < window[0] or end_min > window[1]:
            raise InvariantViolation(
                "The doctor's hours must sit inside the branch's hours.",
                code="doctor_hours_outside_branch",
                details={
                    "weekday": weekday,
                    "open": minutes_text(window[0]),
                    "close": minutes_text(window[1]),
                },
            )
        if end_min <= start_min:
            raise ValidationFailed(
                "The end is after the start.",
                code="hours_order",
                field_errors={"days": [str(weekday)]},
            )
        clinic_number = row.get("clinic_number")
        if clinic_number is not None and (clinic_number < 1 or clinic_number > conf.clinics_count):
            raise InvariantViolation(
                "That clinic does not exist in this branch.",
                code="clinic_out_of_range",
                details={"clinics_count": conf.clinics_count},
            )
        # The editor names a clinic, so a day carries a clinic id and the row stores the link. The
        # legacy number only labels a day that has no clinic row, and it is left exactly as it was
        # while the day stays in the clinic it was in.
        was = previous.get(weekday)
        was_clinic = was.clinic_id if was is not None else None
        was_number = was.clinic_number if was is not None else None
        clinic_id = _picked_clinic(branch, row, was_clinic, was_number)
        if clinic_id is not None:
            clinic_number = was_number if clinic_id == was_clinic else None
        break_start, break_end = row.get("break_start"), row.get("break_end")
        if (break_start is None) != (break_end is None):
            raise ValidationFailed(
                "A break needs both ends.",
                code="break_incomplete",
                field_errors={"days": [str(weekday)]},
            )
        if break_start is not None:
            if not (start_min <= open_minutes(break_start) < close_minutes(break_end) <= end_min):
                raise ValidationFailed(
                    "The break sits inside the hours.",
                    code="break_outside_hours",
                    field_errors={"days": [str(weekday)]},
                )
        cleaned.append(
            {
                "weekday": weekday,
                "start_time": start,
                "end_time": end,
                "break_start": break_start,
                "break_end": break_end,
                "clinic_number": clinic_number,
                "clinic_id": clinic_id,
            }
        )
    for row in cleaned:
        outside = _appointments_outside(
            doctor.pk,
            branch.pk,
            row["weekday"],
            open_minutes(row["start_time"]),
            close_minutes(row["end_time"]),
        )
        if outside:
            raise InvariantViolation(
                _outside_message(outside),
                code="appointments_outside_hours",
                details={
                    "doctor": doctor.pk,
                    "count": len(outside),
                    "first": outside[0].pk,
                    "patient": outside[0].patient.full_name,
                    "start": outside[0].start.isoformat(),
                },
            )
    before = [
        {
            "weekday": r.weekday,
            "start": str(r.start_time),
            "end": str(r.end_time),
            "clinic": r.clinic_number,
            "clinic_name": r.clinic.name_ar if r.clinic_id else None,
        }
        for r in DoctorHours.objects.filter(
            doctor_id=doctor.pk, branch_id=branch.pk, is_deleted=False
        ).select_related("clinic")
    ]
    for old in DoctorHours.objects.filter(doctor_id=doctor.pk, branch_id=branch.pk):
        old.delete()
    for row in cleaned:
        DoctorHours.objects.create(doctor=doctor, branch=branch, created_by=user, **row)
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="appointments.doctor_hours",
        object_id=doctor.pk,
        before={"days": before},
        after={
            "days": [
                {
                    "weekday": r["weekday"],
                    "start": str(r["start_time"]),
                    "end": str(r["end_time"]),
                    "clinic": r["clinic_number"],
                    "clinic_name": _clinic_name(r["clinic_id"]),
                }
                for r in cleaned
            ]
        },
        ip=ip,
    )
    return doctor_hours(doctor.pk, branch.pk)


def _clinic_name(clinic_id: int | None) -> str | None:
    if clinic_id is None:
        return None
    return Clinic.objects.filter(pk=clinic_id).values_list("name_ar", flat=True).first()


def doctor_hours(doctor_id: int, branch_id: int) -> list[dict]:
    return [
        {
            "weekday": r.weekday,
            "start_time": r.start_time,
            "end_time": r.end_time,
            "break_start": r.break_start,
            "break_end": r.break_end,
            "clinic_number": r.clinic_number,
            # The clinic row the day sits in, and its name: the name is what every screen shows.
            "clinic": r.clinic_id,
            "clinic_name": r.clinic.name_ar if r.clinic_id else None,
        }
        for r in DoctorHours.objects.filter(
            doctor_id=doctor_id, branch_id=branch_id, is_deleted=False
        )
        .select_related("clinic")
        .order_by("weekday")
    ]


@transaction.atomic
def set_doctor_exception(
    *,
    user: User,
    doctor_id: int,
    branch_id: int,
    date,
    day_off: bool,
    start_time: time | None = None,
    end_time: time | None = None,
    note: str = "",
    clinic=UNSET,
    ip: str | None = None,
):
    """A dated change to one doctor's usual hours: a day off, or different hours for that date."""
    branch = _branch_for(user, branch_id)
    doctor = User.objects.filter(pk=doctor_id, is_active=True).first()
    if doctor is None:
        raise NotFoundInBranch("Not found.")
    if not day_off:
        if start_time is None or end_time is None:
            raise ValidationFailed(
                "Give the hours, or mark it a day off.",
                code="exception_incomplete",
                field_errors={"start_time": ["required"]},
            )
        window = branch_window(branch.pk, date.weekday())
        if (
            window is None
            or open_minutes(start_time) < window[0]
            or close_minutes(end_time) > window[1]
            or close_minutes(end_time) <= open_minutes(start_time)
        ):
            raise InvariantViolation(
                "Those hours do not sit inside the branch's hours that day.",
                code="exception_outside_branch",
                details={"weekday": date.weekday()},
            )
    obj = DoctorException.objects.filter(
        doctor_id=doctor.pk, branch_id=branch.pk, date=date, is_deleted=False
    ).first()
    before = (
        None
        if obj is None
        else {
            "day_off": obj.day_off,
            "start": str(obj.start_time),
            "end": str(obj.end_time),
            "clinic": obj.clinic_id,
        }
    )
    if obj is None:
        obj = DoctorException(doctor=doctor, branch=branch, date=date, created_by=user)
    obj.day_off = day_off
    obj.start_time = None if day_off else start_time
    obj.end_time = None if day_off else end_time
    obj.note = (note or "")[:200]
    # A day off sits in no clinic. Hours given without a clinic keep the one the exception already
    # carried, and a request that names one is checked against the branch like the week is.
    if day_off:
        obj.clinic_id = None
    elif clinic is not UNSET:
        obj.clinic_id = _picked_clinic(branch, {"clinic": clinic}, None, None)
    obj.save()
    record_audit(
        # A new dated exception is a create; editing the same date is an update.
        action=AuditAction.CREATE if before is None else AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="appointments.doctor_exception",
        object_id=obj.pk,
        before=before,
        after={
            "day_off": obj.day_off,
            "start": str(obj.start_time),
            "end": str(obj.end_time),
            "date": str(date),
            "clinic": obj.clinic_id,
        },
        ip=ip,
    )
    return obj


@transaction.atomic
def delete_doctor_exception(*, user: User, exception_id: int, ip: str | None = None):
    obj = DoctorException.objects.filter(pk=exception_id, is_deleted=False).first()
    if obj is None or obj.branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    obj.is_deleted = True
    obj.deleted_at = timezone.now()
    obj.save(update_fields=["is_deleted", "deleted_at"])
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=obj.branch,
        object_type="appointments.doctor_exception",
        object_id=obj.pk,
        before={"date": str(obj.date), "day_off": obj.day_off},
        ip=ip,
    )
    return obj


def exceptions_for(doctor_id: int, branch_id: int) -> list[DoctorException]:
    return list(
        DoctorException.objects.filter(
            doctor_id=doctor_id, branch_id=branch_id, is_deleted=False
        )
        .select_related("clinic")
        .order_by("date")
    )


def doctors_in_branch(branch_id: int) -> list[User]:
    """The doctors who work in this branch, for the schedule picker.

    A manager may only reach their own branches here: the branch id is checked by the caller
    against allowed_branch_ids, the same way every other settings read is.
    """
    from apps.core.permissions_registry import RoleCode

    return list(
        User.objects.filter(
            branches__pk=branch_id,
            role__code=RoleCode.DOCTOR.value,
            is_active=True,
        )
        .distinct()
        .order_by("full_name")
    )
