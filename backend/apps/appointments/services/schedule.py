"""Working hours and slot arithmetic. Local time is Africa/Cairo; storage is UTC."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    SLOT_MINUTES,
    DoctorException,
    DoctorHours,
    close_minutes,
    open_minutes,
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
    """Shape of a booking: aware, on the 15-minute grid, an approved length, inside one local day.

    The day runs from midnight to midnight. A visit may end at 00:00, which is how a branch that
    closes at midnight books its last slot, but it may not start at midnight of the next day or
    run past it. Which hours inside the day a branch actually trades is its own week, enforced by
    require_working against the doctor's hours. A wrong value is refused, never rounded."""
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
    ends_at_midnight = le.date() == ls.date() + timedelta(days=1) and le.time() == time(0, 0)
    if ls.date() != le.date() and not ends_at_midnight:
        raise ValidationFailed(
            "An appointment has to sit inside one day.",
            field_errors={"start": ["The visit crosses midnight."]},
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
    clear of the break.

    Compared in minutes from the start of that local day, so a doctor whose day ends at 00:00 is
    on until midnight and the centre's clock decides it, not the server's UTC offset."""
    ls, le = to_local(start), to_local(end)
    hours = hours_on(doctor_id, branch_id, ls.date())
    refuse = InvariantViolation(
        "The doctor is not working at that time.", code="outside_working_hours"
    )
    if hours is None:
        raise refuse
    midnight = datetime.combine(ls.date(), time(0, 0), tzinfo=CAIRO)
    start_min = int((ls - midnight).total_seconds() // 60)
    end_min = int((le - midnight).total_seconds() // 60)
    if start_min < open_minutes(hours["start"]) or end_min > close_minutes(hours["end"]):
        raise refuse
    bs, be = hours["break_start"], hours["break_end"]
    if bs and be and start_min < close_minutes(be) and end_min > open_minutes(bs):
        raise refuse
