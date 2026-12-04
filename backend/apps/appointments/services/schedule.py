"""Working hours and slot arithmetic. Local time is Africa/Cairo; storage is UTC."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    DAY_END_HOUR,
    DAY_START_HOUR,
    SLOT_MINUTES,
    DoctorException,
    DoctorHours,
)
from apps.core.errors import InvariantViolation, ValidationFailed

CAIRO = ZoneInfo("Africa/Cairo")


def to_local(moment: datetime) -> datetime:
    return moment.astimezone(CAIRO)


def at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=CAIRO)


def day_bounds(day: date) -> tuple[datetime, datetime]:
    return at(day, time(0, 0)), at(day, time(0, 0)) + timedelta(days=1)


def validate_times(start: datetime, end: datetime) -> None:
    """Shape of a booking: aware, on the 15-minute grid, an approved length, inside one local
    day and the centre's 9:00 to 23:00 window. A wrong value is refused, never rounded."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValidationFailed("Times need a UTC offset.", field_errors={"start": ["No offset."]})
    ls, le = to_local(start), to_local(end)
    for name, value in (("start", ls), ("end", le)):
        if value.minute % SLOT_MINUTES or value.second or value.microsecond:
            raise ValidationFailed(
                "Times must fall on a 15-minute mark.", field_errors={name: ["Not on the grid."]}
            )
    minutes = int((le - ls).total_seconds() // 60)
    if minutes not in ALLOWED_DURATIONS:
        raise ValidationFailed(
            "Allowed lengths are 15, 30, 45, 60, 90 or 120 minutes.",
            field_errors={"end": ["Length not allowed."]},
            code="duration_not_allowed",
        )
    if (
        ls.date() != le.date()
        or ls.hour < DAY_START_HOUR
        or (le.hour * 60 + le.minute > DAY_END_HOUR * 60)
    ):
        raise ValidationFailed(
            "Appointments run between 09:00 and 23:00 on one day.",
            field_errors={"start": ["Outside 09:00 to 23:00."]},
            code="outside_centre_hours",
        )


def slot_starts(start: datetime, end: datetime) -> list[datetime]:
    out, cursor = [], start
    while cursor < end:
        out.append(cursor)
        cursor += timedelta(minutes=SLOT_MINUTES)
    return out


def hours_on(doctor_id: int, branch_id: int, day: date) -> dict | None:
    """The hours that apply on a date: a dated exception wins over the weekday pattern. None
    means not working (day off, or no pattern for that weekday)."""
    exc = DoctorException.objects.filter(doctor_id=doctor_id, branch_id=branch_id, date=day).first()
    if exc is not None:
        if exc.day_off:
            return None
        return {
            "start": exc.start_time,
            "end": exc.end_time,
            "break_start": None,
            "break_end": None,
            "clinic_number": None,
            "exception": exc.note or "extra",
        }
    usual = DoctorHours.objects.filter(
        doctor_id=doctor_id, branch_id=branch_id, weekday=day.weekday()
    ).first()
    if usual is None:
        return None
    return {
        "start": usual.start_time,
        "end": usual.end_time,
        "break_start": usual.break_start,
        "break_end": usual.break_end,
        "clinic_number": usual.clinic_number,
    }


def require_working(doctor_id: int, branch_id: int, start: datetime, end: datetime) -> None:
    """409 outside_working_hours unless the whole booking sits inside the doctor's hours and
    clear of the break."""
    ls, le = to_local(start), to_local(end)
    hours = hours_on(doctor_id, branch_id, ls.date())
    refuse = InvariantViolation(
        "The doctor is not working at that time.", code="outside_working_hours"
    )
    if hours is None:
        raise refuse
    if ls.time() < hours["start"] or le.time() > hours["end"]:
        raise refuse
    bs, be = hours["break_start"], hours["break_end"]
    if bs and be and ls.time() < be and le.time() > bs:
        raise refuse
