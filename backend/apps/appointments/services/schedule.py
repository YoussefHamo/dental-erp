"""Working hours and slot arithmetic. Local time is Africa/Cairo; storage is UTC."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    DAY_MINUTES,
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


def day_start(day: date) -> datetime:
    """The first instant whose Cairo calendar date is `day`.

    Midnight is not always the start of the local day. On the day summer time starts the clock jumps
    00:00 to 01:00 and midnight never happens; on the day it ends the clock falls back and the local
    day runs an hour longer. Stepping in real time from three hours before wall-clock midnight finds
    the real boundary on both, instead of trusting a time of day that may not exist."""
    base = datetime.combine(day, time(0, 0), tzinfo=CAIRO).astimezone(timezone.utc)
    cursor = base - timedelta(hours=3)
    for _ in range(25):  # a transition moves the boundary by at most an hour
        if to_local(cursor).date() == day:
            return cursor
        cursor += timedelta(minutes=15)
    return base


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """The local day as an instant pair: [its first instant, the next day's first instant)."""
    return day_start(day), day_start(day + timedelta(days=1))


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
    # Instants, never two local wall clocks: the hour a day skips or repeats would otherwise read
    # as a different number of minutes than the visit really lasts.
    start_utc, end_utc = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    minutes = int((end_utc - start_utc).total_seconds() // 60)
    if minutes not in ALLOWED_DURATIONS:
        raise ValidationFailed(
            "Allowed lengths are 15, 30, 45, 60, 90 or 120 minutes.",
            field_errors={"end": ["Length not allowed."]},
            code="duration_not_allowed",
        )
    day = ls.date()
    if start_utc < day_start(day) or end_utc > day_start(day + timedelta(days=1)):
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
    means not working (day off, or no pattern for that weekday).

    The clinic comes with them, because a counter groups doctors by the clinic they sit in that day.
    An exception carries its own clinic; one saved before exceptions had one falls back to the
    clinic the doctor usually sits in that weekday, so an extra shift does not vanish from every
    counter.
    """
    usual = None
    exc = (
        DoctorException.objects.filter(doctor_id=doctor_id, branch_id=branch_id, date=day)
        .select_related("clinic")
        .first()
    )
    if exc is not None:
        if exc.day_off:
            return None
        clinic = exc.clinic
        if clinic is None:
            usual = _usual_hours(doctor_id, branch_id, day)
            clinic = usual.clinic if usual is not None else None
        return {
            "start": exc.start_time,
            "end": exc.end_time,
            "break_start": None,
            "break_end": None,
            "clinic_number": usual.clinic_number if usual is not None else None,
            "clinic": clinic.pk if clinic is not None else None,
            "clinic_name": clinic.name_ar if clinic is not None else None,
            "exception": exc.note or "extra",
        }
    if usual is None:
        usual = _usual_hours(doctor_id, branch_id, day)
    if usual is None:
        return None
    return {
        "start": usual.start_time,
        "end": usual.end_time,
        "break_start": usual.break_start,
        "break_end": usual.break_end,
        "clinic_number": usual.clinic_number,
        # The row a counter groups. Null on a week saved before clinics were rows, which the
        # backfill filled in; the number is still what every screen reads.
        "clinic": usual.clinic_id,
        "clinic_name": usual.clinic.name_ar if usual.clinic_id else None,
    }


def _usual_hours(doctor_id: int, branch_id: int, day: date):
    return (
        DoctorHours.objects.filter(doctor_id=doctor_id, branch_id=branch_id, weekday=day.weekday())
        .select_related("clinic")
        .first()
    )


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
    # Wall-clock minutes inside the day, the way the hours are written. A visit that ends when the
    # local day ends reads as 1440 even on the day that boundary is 01:00 on the clock, which is the
    # last quarter of 23 April: 23:45 to the end of the day, not 25 hours after midnight.
    start_min = ls.hour * 60 + ls.minute
    end_min = DAY_MINUTES if le.date() != ls.date() else le.hour * 60 + le.minute
    if start_min < open_minutes(hours["start"]) or end_min > close_minutes(hours["end"]):
        raise refuse
    bs, be = hours["break_start"], hours["break_end"]
    if bs and be and start_min < close_minutes(be) and end_min > open_minutes(bs):
        raise refuse
