import threading
from datetime import date, datetime, timedelta

import pytest
from django.db import connection

from apps.appointments.models import Appointment, AppointmentSlot, DoctorException
from apps.appointments.services.schedule import day_bounds
from apps.appointments.tests.helpers import (
    MONDAY,
    URL,
    book_body,
    give_hours,
    iso,
    new_patient,
    when,
)
from apps.core.models import AuditLog, Branch
from apps.patients.tests.helpers import client_for


@pytest.fixture
def world(make_user):
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor)
    reception = client_for(make_user)
    return {
        "doctor": doctor,
        "reception": reception,
        "patient": new_patient(make_user),
        "mk": make_user,
    }


def book(world, **over):
    return world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], **over), format="json"
    )


# --- booking and working hours ----------------------------------------------------------------
def test_reception_books_a_slot_and_it_takes_two_15_minute_slots(world):
    response = book(world)
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["status"] == "booked" and body["patient"]["file_number"] == "MI-000001"
    assert AppointmentSlot.objects.filter(appointment_id=body["id"]).count() == 2
    assert AuditLog.objects.filter(object_type="appointment", action="create").count() == 1


@pytest.mark.parametrize(
    ("hh", "mm", "minutes"),
    [(16, 45, 30), (12, 45, 30), (13, 30, 30), (13, 0, 60)],
)
def test_outside_working_hours_or_in_the_break_is_a_409(world, hh, mm, minutes):
    response = book(world, hh=hh, mm=mm, minutes=minutes)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "outside_working_hours"
    assert AppointmentSlot.objects.count() == 0


def test_booking_right_up_to_the_break_and_the_end_of_day_is_fine(world):
    assert book(world, hh=12, mm=30, minutes=30).status_code == 201
    assert book(world, hh=14, mm=0, minutes=30).status_code == 201
    assert book(world, hh=16, mm=30, minutes=30).status_code == 201


def test_a_day_off_and_an_extra_hours_exception(world):
    branch = Branch.objects.get(code="MI")
    DoctorException.objects.create(doctor=world["doctor"], branch=branch, date=MONDAY, day_off=True)
    assert book(world).json()["error"]["code"] == "outside_working_hours"
    DoctorException.objects.filter(date=MONDAY).update(
        day_off=False, start_time=when(MONDAY, 18).time(), end_time=when(MONDAY, 21).time()
    )
    assert book(world, hh=19).status_code == 201
    assert book(world, hh=10).status_code == 409


def test_a_weekday_without_hours_is_not_bookable(make_user):
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor, weekdays=[1])  # Tuesday only
    client = client_for(make_user)
    patient = new_patient(make_user)
    response = client.post(URL, book_body(patient, doctor), format="json")
    assert response.status_code == 409


@pytest.mark.parametrize(
    "over",
    [
        {"minutes": 20},
        {"minutes": 75},
        {"mm": 10},
    ],
)
def test_wrong_lengths_and_off_grid_times_are_400_not_rounded(world, over):
    assert book(world, **over).status_code == 400


def test_a_visit_may_end_at_midnight_but_not_run_past_it(make_user):
    """The bookable day is midnight to midnight now, not 9 to 11.

    A branch that closes at midnight books its last slot as 23:00 to 00:00; a visit that would
    spill into the next morning is still refused, because a branch trading past midnight is not
    supported yet.
    """
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor, start=(20, 0), end=(0, 0), brk=None)
    client = client_for(make_user)
    patient = new_patient(make_user)
    last = client.post(URL, book_body(patient, doctor, hh=23, minutes=60), format="json")
    assert last.status_code == 201, last.json()
    past = client.post(URL, book_body(patient, doctor, hh=23, mm=30, minutes=90), format="json")
    assert past.status_code == 400
    assert past.json()["error"]["code"] == "outside_centre_hours"


# --- the two days the Cairo clock moves --------------------------------------------------------
def test_the_last_quarter_of_23_april_is_the_end_of_that_day_not_01_00(make_user):
    """Summer time starts at 24:00 on 23 April, so 00:00 on the 24th never happens and the instant
    a 23:45 visit ends on reads 01:00 on the 24th. It is still the end of the 23rd, and the branch
    that closes at midnight books it: 21:45Z to 22:00Z, fifteen real minutes, not twenty-five hours
    after midnight."""
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor, start=(7, 0), end=(0, 0), brk=None)
    client = client_for(make_user)
    patient = new_patient(make_user)
    start, end = day_bounds(date(2026, 4, 23))
    assert start.isoformat() == "2026-04-22T22:00:00+00:00"
    assert end.isoformat() == "2026-04-23T22:00:00+00:00"
    body = {
        "patient": patient,
        "doctor": doctor.pk,
        "start": "2026-04-23T23:45:00+02:00",
        "end": "2026-04-24T00:00:00+02:00",
        "reason": "كشف",
    }
    ok = client.post(URL, body, format="json")
    assert ok.status_code == 201, ok.json()
    stored = Appointment.objects.get(pk=ok.json()["id"])
    assert stored.start.isoformat() == "2026-04-23T21:45:00+00:00"
    assert stored.end.isoformat() == "2026-04-23T22:00:00+00:00"
    # A visit that would run past that boundary is still refused, not rounded.
    over = dict(body, end="2026-04-24T00:15:00+02:00")
    past = client.post(URL, over, format="json")
    assert past.status_code == 400
    assert past.json()["error"]["code"] == "outside_centre_hours"


def test_the_local_day_is_23_or_25_hours_when_the_clock_moves():
    """The day is an instant pair, so a day that skips an hour or repeats one measures it."""
    for day, hours in [(date(2026, 4, 23), 24), (date(2026, 4, 24), 23), (date(2026, 10, 29), 25)]:
        start, end = day_bounds(day)
        assert end - start == timedelta(hours=hours), day


def test_the_hour_29_october_has_twice_books_as_two_different_instants(make_user):
    """The night summer time ends, 23:00 happens twice. The grid offers the first pass; a second
    pass is a different instant, so it is a second booking, not a clash."""
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor, start=(7, 0), end=(0, 0), brk=None)
    client = client_for(make_user)
    patient = new_patient(make_user)
    for start, end in [("23:00:00+03:00", "23:30:00+03:00"), ("23:00:00+02:00", "23:30:00+02:00")]:
        body = {
            "patient": patient,
            "doctor": doctor.pk,
            "start": f"2026-10-29T{start}",
            "end": f"2026-10-29T{end}",
            "reason": "كشف",
        }
        response = client.post(URL, body, format="json")
        assert response.status_code == 201, response.json()
    starts = sorted(a.start.isoformat() for a in Appointment.objects.all())
    assert starts == ["2026-10-29T20:00:00+00:00", "2026-10-29T21:00:00+00:00"]


@pytest.mark.parametrize(
    ("clock", "minutes", "want_start", "want_end"),
    [
        ("23:45", 15, "20:45:00", "21:00:00"),
        ("23:30", 30, "20:30:00", "21:00:00"),
        ("23:00", 60, "20:00:00", "21:00:00"),
        ("22:00", 120, "19:00:00", "21:00:00"),
    ],
)
def test_a_late_visit_on_29_october_keeps_its_length(
    make_user, clock, minutes, want_start, want_end
):
    """The chips that reach midnight on the night the clock falls back start in the first pass, so
    the end has to be the start instant plus the length. Wall-clock arithmetic sends 75 minutes for
    a 15-minute chip and 90 or 120 for a 30- or 60-minute one, and the last two are legal lengths:
    the visit would silently be three times as long as the screen said."""
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor, start=(7, 0), end=(0, 0), brk=None)
    client = client_for(make_user)
    patient = new_patient(make_user)
    start = datetime.fromisoformat(f"2026-10-29T{clock}:00+03:00")
    body = {
        "patient": patient,
        "doctor": doctor.pk,
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=minutes)).isoformat(),
        "reason": "كشف",
    }
    response = client.post(URL, body, format="json")
    assert response.status_code == 201, (clock, minutes, response.json())
    stored = Appointment.objects.get(pk=response.json()["id"])
    assert stored.start.isoformat() == f"2026-10-29T{want_start}+00:00", (clock, minutes)
    assert stored.end.isoformat() == f"2026-10-29T{want_end}+00:00", (clock, minutes)
    assert stored.end - stored.start == timedelta(minutes=minutes)


# --- no double booking -------------------------------------------------------------------------
def test_overlap_is_refused_and_adjacent_is_allowed(world):
    assert book(world, hh=10, mm=0, minutes=60).status_code == 201
    for hh, mm, minutes in [(10, 0, 30), (10, 30, 30), (9, 45, 30), (10, 45, 30)]:
        response = book(world, hh=hh, mm=mm, minutes=minutes)
        assert response.status_code == 409, (hh, mm)
        assert response.json()["error"]["code"] == "slot_taken"
    assert book(world, hh=9, mm=30, minutes=30).status_code == 201
    assert book(world, hh=11, mm=0, minutes=30).status_code == 201


@pytest.mark.django_db(transaction=True)
def test_the_same_slot_booked_in_parallel_succeeds_exactly_once(world):
    from apps.appointments.services import booking
    from apps.core.errors import InvariantViolation
    from apps.core.models import User
    from apps.patients.models import Patient

    patient = Patient.objects.get(pk=world["patient"])
    user = User.objects.filter(role__code="reception").first()
    results, errors = [], []

    def worker():
        try:
            start = when(MONDAY, 11)
            appt = booking.create_appointment(
                user=user,
                patient=patient,
                doctor_id=world["doctor"].pk,
                start=start,
                end=start + timedelta(minutes=30),
            )
            results.append(appt.pk)
        except InvariantViolation as exc:
            errors.append(exc.code)
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            errors.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 1 and errors == ["slot_taken"] * 7, (results, errors)
    assert AppointmentSlot.objects.count() == 2


def test_the_database_itself_refuses_a_second_claim_on_a_slot(world):
    """Bypass the service: the unique constraint alone must stop it."""
    from django.db import IntegrityError, transaction

    first = book(world).json()["id"]
    slot = AppointmentSlot.objects.filter(appointment_id=first).first()
    with pytest.raises(IntegrityError), transaction.atomic():
        AppointmentSlot.objects.create(
            appointment_id=first, doctor_id=slot.doctor_id, slot_start=slot.slot_start
        )


# --- move, resize -----------------------------------------------------------------------------
def test_move_and_resize_reclaim_slots_and_audit_before_after(world):
    appt = book(world).json()["id"]
    moved = world["reception"].patch(
        f"{URL}{appt}/", {"start": iso(MONDAY, 11), "end": iso(MONDAY, 12)}, format="json"
    )
    assert moved.status_code == 200, moved.json()
    assert AppointmentSlot.objects.filter(appointment_id=appt).count() == 4
    log = AuditLog.objects.filter(object_type="appointment", action="update").get()
    assert log.before["start"] != log.after["start"] and "reason" not in log.after
    assert book(world, hh=10).status_code == 201  # the old time is free again


def test_moving_into_a_taken_slot_is_409_and_leaves_the_original_intact(world):
    book(world, hh=10)
    other = book(world, hh=11).json()["id"]
    response = world["reception"].patch(
        f"{URL}{other}/", {"start": iso(MONDAY, 10), "end": iso(MONDAY, 10, 30)}, format="json"
    )
    assert response.status_code == 409
    assert AppointmentSlot.objects.filter(appointment_id=other).count() == 2
    kept = world["reception"].get(f"{URL}{other}/").json()
    # the same instant, whatever offset the API prints it in
    assert datetime.fromisoformat(kept["start"]) == datetime.fromisoformat(iso(MONDAY, 11))


def test_moving_outside_hours_is_409(world):
    appt = book(world).json()["id"]
    response = world["reception"].patch(
        f"{URL}{appt}/", {"start": iso(MONDAY, 17), "end": iso(MONDAY, 17, 30)}, format="json"
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "outside_working_hours"


def test_moving_to_another_doctor_in_the_branch(world):
    second = world["mk"]("doctor", ["MI"])
    give_hours(second)
    appt = book(world).json()["id"]
    response = world["reception"].patch(f"{URL}{appt}/", {"doctor": second.pk}, format="json")
    assert response.status_code == 200 and response.json()["doctor"]["id"] == second.pk
    assert not AppointmentSlot.objects.filter(doctor=world["doctor"]).exists()
    outsider = world["mk"]("doctor", ["SM"])
    response = world["reception"].patch(f"{URL}{appt}/", {"doctor": outsider.pk}, format="json")
    assert response.status_code == 400


def test_the_grid_carries_the_times_the_doctor_already_has_in_any_branch(world):
    """A doctor cannot be in two places at once: the form must not offer a time taken elsewhere
    (reviewer, 6 Dec: booking in Miami offered 3 PM the doctor already had in Samouha)."""
    assert book(world, hh=15, mm=0, minutes=60).status_code == 201
    day = MONDAY.isoformat()
    mine = (
        world["reception"]
        .get(f"/api/v1/schedule/?date={day}&branch={world['doctor'].branches.first().pk}")
        .json()
    )
    row = next(d for d in mine["doctors"] if d["id"] == world["doctor"].pk)
    assert row["busy"] == ["15:00", "15:15", "15:30", "15:45"]
    # Times only: nothing about the patient, the reason or the money travels with them.
    assert set(row) >= {"id", "full_name", "hours", "busy"}
    assert isinstance(row["busy"][0], str)
