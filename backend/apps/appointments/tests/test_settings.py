"""Settings → المواعيد: branch hours, clinics, durations, a doctor's week (spec 05).

Every refusal here is checked twice: the code, and that nothing was written.
"""

from __future__ import annotations

from datetime import time

import pytest

from apps.appointments.models import BranchHours, BranchSettings, DoctorException, DoctorHours
from apps.appointments.services import settings as service
from apps.appointments.tests.helpers import MONDAY, URL, book_body, give_hours, new_patient
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditLog, Branch
from apps.patients.tests.helpers import client_for


@pytest.fixture
def branch(seeded):
    return Branch.objects.get(code="MI")


@pytest.fixture
def world(make_user, branch):
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor)
    return {
        "owner": make_user("owner", ["MI"]),
        "manager": make_user("branch_manager", ["MI"]),
        "doctor": doctor,
        "branch": branch,
        "reception": client_for(make_user),
        "owner_client": client_for(make_user, "owner", ["MI"]),
        "manager_client": client_for(make_user, "branch_manager", ["MI"]),
        "patient": new_patient(make_user),
        "make_user": make_user,
    }


def clear_doctor_hours(world):
    for row in DoctorHours.objects.filter(doctor=world["doctor"]):
        row.delete()


def set_hours(world, days):
    return service.set_branch_hours(user=world["owner"], branch_id=world["branch"].pk, days=days)


def day(weekday, start, end):
    return {"weekday": weekday, "open_time": time(*start), "close_time": time(*end)}


# --- the fallback: a branch that never set its own hours is open around the clock --------------
def test_a_branch_with_no_rows_is_open_all_day_and_still_books_both_edges(world):
    branch = world["branch"]
    assert BranchHours.objects.filter(branch=branch).count() == 0
    assert service.branch_window(branch.pk, 0) == (0, 24 * 60)
    rows = service.branch_hours(branch.pk)
    assert len(rows) == 7 and all(r["is_default"] for r in rows)
    assert {(r["open_time"], r["close_time"]) for r in rows} == {(time(0), time(0))}

    long_day = world["make_user"]("doctor", ["MI"])
    give_hours(long_day, start=(7, 0), end=(23, 45), brk=None)
    early = world["reception"].post(
        URL, book_body(world["patient"], long_day, hh=7), format="json"
    )
    assert early.status_code == 201, early.json()
    late = world["reception"].post(URL, book_body(world["patient"], long_day, hh=23), format="json")
    assert late.status_code == 201, late.json()


def test_a_branch_can_open_before_nine_and_close_at_midnight(world):
    """The centre sets its own hours (spec 05): 7am and midnight are ordinary days now.

    The window used to be fixed at 9am to 11pm, so this week was refused outright.
    """
    clear_doctor_hours(world)
    rows = set_hours(world, [day(0, (7, 0), (0, 0)), day(1, (0, 0), (23, 45))])
    assert service.branch_window(world["branch"].pk, 0) == (7 * 60, 24 * 60)
    assert service.branch_window(world["branch"].pk, 1) == (0, 23 * 60 + 45)
    # A closing time of 00:00 is stored as 00:00 and read as midnight at the end of the day.
    assert rows[0]["close_time"] == time(0, 0)


def test_a_branch_that_closes_before_it_opens_is_refused_as_overnight(world):
    """Trading past midnight is not supported, so 18:00 to 02:00 is refused, not read as 18-26."""
    clear_doctor_hours(world)
    with pytest.raises(ValidationFailed) as caught:
        set_hours(world, [day(0, (18, 0), (2, 0))])
    assert caught.value.code == "hours_order"
    assert "midnight" in caught.value.message
    assert BranchHours.objects.filter(branch=world["branch"]).count() == 0


def test_a_visit_can_book_the_last_quarter_of_a_day_that_closes_at_midnight(world):
    """23:30 to 00:00 is inside a branch open 07:00 to 00:00 and outside the old 9-to-11 window."""
    clear_doctor_hours(world)
    set_hours(world, [day(0, (7, 0), (0, 0))])
    set_doctor(world, [doctor_days(0, (7, 0), (0, 0))])
    booked = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], hh=23, mm=30, minutes=30), format="json"
    )
    assert booked.status_code == 201, booked.json()
    early = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], hh=7), format="json"
    )
    assert early.status_code == 201, early.json()


def test_a_branch_week_replaces_the_fallback_and_leaves_the_other_days_shut(world):
    clear_doctor_hours(world)
    rows = set_hours(world, [day(0, (10, 0), (18, 0))])
    assert rows[0]["is_default"] is False
    assert service.branch_window(world["branch"].pk, 0) == (10 * 60, 18 * 60)
    assert service.branch_window(world["branch"].pk, 1) is None
    assert BranchHours.objects.filter(branch=world["branch"]).count() == 1
    assert AuditLog.objects.filter(object_type="appointments.branch_hours").exists()


# --- branch hours refusals, each writing nothing ----------------------------------------------
@pytest.mark.parametrize(
    ("days", "code"),
    [
        ([day(7, (10, 0), (18, 0))], "bad_weekday"),
        ([day(0, (10, 0), (18, 0)), day(0, (11, 0), (19, 0))], "duplicate_weekday"),
        ([day(0, (18, 0), (10, 0))], "hours_order"),
        ([day(0, (10, 0), (10, 0))], "hours_order"),
    ],
)
def test_a_bad_branch_week_is_refused_and_writes_nothing(world, days, code):
    with pytest.raises(ValidationFailed) as caught:
        set_hours(world, days)
    assert caught.value.code == code
    assert BranchHours.objects.filter(branch=world["branch"]).count() == 0
    assert not AuditLog.objects.filter(object_type="appointments.branch_hours").exists()


def test_branch_hours_that_squeeze_a_doctors_week_are_refused_and_write_nothing(world):
    with pytest.raises(InvariantViolation) as caught:
        set_hours(world, [day(0, (10, 0), (18, 0))])
    assert caught.value.code == "doctor_hours_outside_branch"
    assert world["doctor"].full_name in caught.value.message
    assert BranchHours.objects.filter(branch=world["branch"]).count() == 0


def test_the_refusal_keeps_the_week_that_was_already_saved(world):
    clear_doctor_hours(world)
    set_hours(world, [day(0, (9, 0), (17, 0))])
    with pytest.raises(ValidationFailed):
        set_hours(world, [day(0, (17, 0), (9, 0))])
    saved = BranchHours.objects.get(branch=world["branch"])
    assert (saved.open_time, saved.close_time) == (time(9), time(17))


# --- clinics and durations -------------------------------------------------------------------
def test_the_clinic_count_and_durations_save(world):
    conf = service.set_branch_settings(
        user=world["owner"], branch_id=world["branch"].pk, clinics_count=15, slot_durations=[15, 30]
    )
    assert (conf.clinics_count, list(conf.slot_durations)) == (15, [15, 30])
    assert BranchSettings.objects.get(branch=world["branch"]).clinics_count == 15


@pytest.mark.parametrize(
    ("count", "durations", "code"),
    [
        (0, [15, 30], "clinics_out_of_range"),
        (41, [15, 30], "clinics_out_of_range"),
        (13, [20], "bad_duration"),
        (13, [], "bad_duration"),
        (13, [30, 60], "grid_duration_required"),
    ],
)
def test_bad_branch_settings_are_refused_and_write_nothing(world, count, durations, code):
    with pytest.raises(ValidationFailed) as caught:
        service.set_branch_settings(
            user=world["owner"],
            branch_id=world["branch"].pk,
            clinics_count=count,
            slot_durations=durations,
        )
    assert caught.value.code == code
    assert not BranchSettings.objects.filter(branch=world["branch"]).exists()
    assert not AuditLog.objects.filter(object_type="appointments.branch_settings").exists()


def test_closing_a_clinic_a_doctor_sits_in_is_refused_and_writes_nothing(world):
    with pytest.raises(InvariantViolation) as caught:
        service.set_branch_settings(
            user=world["owner"],
            branch_id=world["branch"].pk,
            clinics_count=3,
            slot_durations=[15, 30],
        )
    assert caught.value.code == "clinic_number_above_count"
    assert world["doctor"].full_name in caught.value.message
    assert not BranchSettings.objects.filter(branch=world["branch"]).exists()


# --- a doctor's week -------------------------------------------------------------------------
def doctor_days(weekday, start, end, **over):
    row = {"weekday": weekday, "start_time": time(*start), "end_time": time(*end)}
    row.update(over)
    return row


def set_doctor(world, days):
    return service.set_doctor_hours(
        user=world["owner"],
        doctor_id=world["doctor"].pk,
        branch_id=world["branch"].pk,
        days=days,
    )


def test_a_doctors_week_saves_with_a_break_and_a_clinic(world):
    rows = set_doctor(
        world,
        [
            doctor_days(
                0, (10, 0), (16, 0), break_start=time(13, 0), break_end=time(14, 0), clinic_number=5
            )
        ],
    )
    assert len(rows) == 1
    assert rows[0]["clinic_number"] == 5
    assert DoctorHours.objects.filter(doctor=world["doctor"]).count() == 1


@pytest.mark.parametrize(
    ("days", "code"),
    [
        ([doctor_days(9, (10, 0), (16, 0))], "bad_weekday"),
        ([doctor_days(0, (10, 0), (16, 0)), doctor_days(0, (11, 0), (15, 0))], "duplicate_weekday"),
        ([doctor_days(0, (10, 0), (16, 0), clinic_number=14)], "clinic_out_of_range"),
        ([doctor_days(0, (10, 0), (16, 0), break_start=time(13, 0))], "break_incomplete"),
        (
            [doctor_days(0, (10, 0), (16, 0), break_start=time(9, 0), break_end=time(11, 0))],
            "break_outside_hours",
        ),
        ([doctor_days(0, (16, 0), (10, 0))], "hours_order"),
    ],
)
def test_a_bad_doctors_week_is_refused_and_writes_nothing(world, days, code):
    before = DoctorHours.objects.filter(doctor=world["doctor"]).count()
    with pytest.raises((ValidationFailed, InvariantViolation)) as caught:
        set_doctor(world, days)
    assert caught.value.code == code
    assert DoctorHours.objects.filter(doctor=world["doctor"]).count() == before
    assert not AuditLog.objects.filter(object_type="appointments.doctor_hours").exists()


def test_a_doctors_hours_outside_the_branch_window_are_refused(world):
    clear_doctor_hours(world)
    set_doctor(world, [doctor_days(1, (9, 0), (17, 0))])
    set_hours(world, [day(0, (12, 0), (20, 0)), day(1, (9, 0), (23, 0))])
    with pytest.raises(InvariantViolation) as caught:
        set_doctor(world, [doctor_days(0, (10, 0), (16, 0))])
    assert caught.value.code == "doctor_hours_outside_branch"


def test_a_doctors_hours_on_a_day_the_branch_is_shut_are_refused(world):
    clear_doctor_hours(world)
    set_doctor(world, [doctor_days(1, (9, 0), (17, 0))])
    set_hours(world, [day(0, (9, 0), (23, 0)), day(1, (9, 0), (23, 0))])
    with pytest.raises(InvariantViolation) as caught:
        set_doctor(world, [doctor_days(3, (10, 0), (16, 0))])
    assert caught.value.code == "branch_closed_that_day"


def test_narrowing_a_doctors_day_over_a_booked_visit_is_refused_and_writes_nothing(world):
    booked = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], hh=10), format="json"
    )
    assert booked.status_code == 201, booked.json()
    before = DoctorHours.objects.filter(doctor=world["doctor"]).count()
    with pytest.raises(InvariantViolation) as caught:
        set_doctor(world, [doctor_days(0, (12, 0), (16, 0))])
    assert caught.value.code == "appointments_outside_hours"
    assert DoctorHours.objects.filter(doctor=world["doctor"]).count() == before


# --- dated exceptions ------------------------------------------------------------------------
def test_a_day_off_is_saved_and_can_be_taken_back(world):
    row = service.set_doctor_exception(
        user=world["owner"],
        doctor_id=world["doctor"].pk,
        branch_id=world["branch"].pk,
        date=MONDAY,
        day_off=True,
        note="إجازة",
    )
    assert DoctorException.objects.filter(pk=row.pk, is_deleted=False).exists()
    service.delete_doctor_exception(user=world["owner"], exception_id=row.pk)
    assert not DoctorException.objects.filter(pk=row.pk, is_deleted=False).exists()
    assert service.exceptions_for(world["doctor"].pk, world["branch"].pk) == []


def test_an_incomplete_exception_is_refused_and_writes_nothing(world):
    with pytest.raises(ValidationFailed) as caught:
        service.set_doctor_exception(
            user=world["owner"],
            doctor_id=world["doctor"].pk,
            branch_id=world["branch"].pk,
            date=MONDAY,
            day_off=False,
            start_time=None,
            end_time=None,
        )
    assert caught.value.code == "exception_incomplete"
    assert not DoctorException.objects.filter(doctor=world["doctor"]).exists()


@pytest.mark.parametrize(("start", "end"), [(time(8, 0), time(12, 0)), (time(10, 0), time(18, 30))])
def test_an_exception_outside_the_branch_hours_is_refused_and_writes_nothing(world, start, end):
    """The branch's own hours decide, whatever they are: this one trades 10:00 to 18:00."""
    clear_doctor_hours(world)
    set_hours(world, [day(0, (10, 0), (18, 0))])
    with pytest.raises(InvariantViolation) as caught:
        service.set_doctor_exception(
            user=world["owner"],
            doctor_id=world["doctor"].pk,
            branch_id=world["branch"].pk,
            date=MONDAY,
            day_off=False,
            start_time=start,
            end_time=end,
        )
    assert caught.value.code == "exception_outside_branch"
    assert not DoctorException.objects.filter(doctor=world["doctor"]).exists()


# --- who may read and write ------------------------------------------------------------------
def test_the_panel_reads_for_a_manager_and_is_refused_for_reception(world):
    owner = world["owner_client"]
    panel = owner.get(f"/api/v1/settings/branches/{world['branch'].pk}/")
    assert panel.status_code == 200, panel.json()
    assert panel.json()["clinics_count"] == 13
    assert len(panel.json()["hours"]) == 7
    assert panel.json()["allowed_durations"] == [15, 30, 45, 60, 90, 120]

    manager = world["manager_client"]
    assert manager.get(f"/api/v1/settings/branches/{world['branch'].pk}/").status_code == 200

    refused = world["reception"].get(f"/api/v1/settings/branches/{world['branch'].pk}/")
    assert refused.status_code == 403


def test_the_eight_statuses_are_listed_read_only(world):
    response = world["owner_client"].get("/api/v1/statuses/")
    assert response.status_code == 200, response.json()
    codes = [row["code"] for row in response.json()]
    assert codes == [
        "booked",
        "confirmed",
        "arrived",
        "progress",
        "done",
        "noshow",
        "cancelled",
        "postponed",
    ]
    assert [row["name_ar"] for row in response.json()][0] == "محجوز"
