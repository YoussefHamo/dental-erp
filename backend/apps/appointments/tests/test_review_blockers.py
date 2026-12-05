"""The settings slice's review: durations that bite, branch reads that 404, and messages that name
the thing blocking the save (spec 05, SECURITY.md s4)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from apps.appointments.models import BranchSettings, DoctorHours
from apps.appointments.services import settings as service
from apps.appointments.tests.helpers import MONDAY, URL, book_body, give_hours, new_patient, when
from apps.core.models import AuditLog, Branch
from apps.patients.tests.helpers import client_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(make_user, seeded):
    branch = Branch.objects.get(code="MI")
    other = Branch.objects.get(code="NS")
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor)
    return {
        "branch": branch,
        "other": other,
        "doctor": doctor,
        "owner": make_user("owner", ["MI", "NS"]),
        "manager_client": client_for(make_user, "branch_manager", ["MI"]),
        "owner_client": client_for(make_user, "owner", ["MI", "NS"]),
        "reception": client_for(make_user),
        "patient": new_patient(make_user),
        "make_user": make_user,
    }


def set_durations(world, durations):
    return service.set_branch_settings(
        user=world["owner"],
        branch_id=world["branch"].pk,
        clinics_count=13,
        slot_durations=durations,
    )


# --- blocker 3: the durations a branch books are the durations it books ------------------------
def test_a_length_the_branch_does_not_book_is_refused(world):
    set_durations(world, [15, 30])
    r = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], minutes=45), format="json"
    )
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "duration_not_enabled"
    assert r.json()["error"]["details"]["allowed"] == [15, 30]
    assert "45" in r.json()["error"]["message"]

    allowed = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], minutes=30), format="json"
    )
    assert allowed.status_code == 201, allowed.json()


def test_resizing_a_visit_to_a_length_the_branch_does_not_book_is_refused(world):
    set_durations(world, [15, 30])
    booked = (
        world["reception"]
        .post(URL, book_body(world["patient"], world["doctor"], minutes=30), format="json")
        .json()
    )
    r = world["reception"].patch(
        f"/api/v1/appointments/{booked['id']}/",
        {"end": (when(MONDAY, 10, 0) + timedelta(minutes=45)).isoformat()},
        format="json",
    )
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "duration_not_enabled"


def test_the_day_calendar_offers_only_the_lengths_the_branch_books(world):
    set_durations(world, [15, 30])
    r = world["reception"].get(
        f"/api/v1/schedule/?date={MONDAY.isoformat()}&branch={world['branch'].pk}"
    )
    assert r.status_code == 200, r.json()
    assert r.json()["durations"] == [15, 30]


def test_a_branch_that_books_every_length_still_takes_forty_five(world):
    r = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], minutes=45), format="json"
    )
    assert r.status_code == 201, r.json()


# --- blocker 4: the reads 404 exactly like the writes ------------------------------------------
def test_a_manager_cannot_read_another_branchs_week(world):
    r = world["manager_client"].get(f"/api/v1/settings/branches/{world['other'].pk}/")
    assert r.status_code == 404, r.json()


def test_a_manager_cannot_read_another_branchs_doctor_week(world):
    other_doctor = world["make_user"]("doctor", ["NS"])
    r = world["manager_client"].get(
        f"/api/v1/settings/branches/{world['other'].pk}/doctors/{other_doctor.pk}/"
    )
    assert r.status_code == 404, r.json()


def test_a_manager_still_reads_their_own_branch(world):
    assert (
        world["manager_client"].get(f"/api/v1/settings/branches/{world['branch'].pk}/").status_code
        == 200
    )
    assert (
        world["manager_client"]
        .get(f"/api/v1/settings/branches/{world['branch'].pk}/doctors/{world['doctor'].pk}/")
        .status_code
        == 200
    )


# --- the owner moves an appointment's status ---------------------------------------------------
def test_the_owner_moves_a_doctors_appointment_status(world):
    booked = (
        world["reception"]
        .post(URL, book_body(world["patient"], world["doctor"], minutes=30), format="json")
        .json()
    )
    r = world["owner_client"].post(
        f"/api/v1/appointments/{booked['id']}/status/", {"status": "confirmed"}, format="json"
    )
    assert r.status_code == 200, r.json()
    assert r.json()["status"] == "confirmed"


# --- the refusal names the appointment ---------------------------------------------------------
def test_the_outside_hours_refusal_names_the_patient_and_the_time(world):
    world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], minutes=30), format="json"
    )
    r = world["owner_client"].put(
        f"/api/v1/settings/branches/{world['branch'].pk}/doctors/{world['doctor'].pk}/",
        {
            "days": [
                {
                    "weekday": MONDAY.weekday(),
                    "start_time": "09:00",
                    "end_time": "09:30",
                    "break_start": None,
                    "break_end": None,
                    "clinic_number": None,
                }
            ]
        },
        format="json",
    )
    assert r.status_code == 409, r.json()
    error = r.json()["error"]
    assert error["code"] == "appointments_outside_hours"
    assert "10:00" in error["message"]
    assert error["details"]["patient"]
    assert error["details"]["start"]


def test_a_cairo_visit_inside_the_new_hours_is_not_refused_as_outside(world):
    """Hours are wall-clock in Africa/Cairo, so a 10:00 visit is compared as 10:00.

    Storage is UTC: that visit is 08:00 in the database. Comparing the stored instant's UTC clock
    against a 09:00 opening refused a save that is plainly legal at the clinic, which is the skew
    this test pins down.
    """
    world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], minutes=30), format="json"
    )
    r = world["owner_client"].put(
        f"/api/v1/settings/branches/{world['branch'].pk}/doctors/{world['doctor'].pk}/",
        {
            "days": [
                {
                    "weekday": MONDAY.weekday(),
                    "start_time": "09:00",
                    "end_time": "22:00",
                    "break_start": None,
                    "break_end": None,
                    "clinic_number": None,
                }
            ]
        },
        format="json",
    )
    assert r.status_code == 200, r.json()
    assert r.json()["days"][0]["start_time"] == "09:00"


def test_a_soft_deleted_hours_row_does_not_block_a_branch_save(world):
    """A pattern someone deleted is gone: it cannot hold the branch's hours hostage."""
    DoctorHours.objects.filter(doctor=world["doctor"], weekday=MONDAY.weekday()).update(
        is_deleted=True
    )
    r = world["owner_client"].put(
        f"/api/v1/settings/branches/{world['branch'].pk}/hours/",
        {"days": [{"weekday": MONDAY.weekday(), "open_time": "10:00", "close_time": "22:00"}]},
        format="json",
    )
    assert r.status_code == 200, r.json()


# --- lowering the clinic count under a doctor is refused ---------------------------------------
def test_lowering_the_clinic_count_below_a_doctors_clinic_is_refused(world):
    DoctorHours.objects.filter(doctor=world["doctor"]).update(clinic_number=2)
    r = world["owner_client"].put(
        f"/api/v1/settings/branches/{world['branch'].pk}/appointments/",
        {"clinics_count": 1, "slot_durations": [15, 30]},
        format="json",
    )
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "clinic_number_above_count"
    assert BranchSettings.objects.filter(branch=world["branch"]).first() is None


# --- a new exception is audited as a create ----------------------------------------------------
def test_a_new_exception_is_audited_as_a_create(world):
    url = f"/api/v1/settings/branches/{world['branch'].pk}/doctors/{world['doctor'].pk}/exceptions/"
    r = world["owner_client"].post(url, {"date": "2026-12-20", "day_off": True}, format="json")
    assert r.status_code == 201, r.json()
    row = (
        AuditLog.objects.filter(
            object_type="appointments.doctor_exception", object_id=r.json()["id"]
        )
        .order_by("-id")
        .first()
    )
    assert row is not None
    assert row.action == "create"

    again = world["owner_client"].post(
        url,
        {"date": "2026-12-20", "day_off": False, "start_time": "10:00", "end_time": "12:00"},
        format="json",
    )
    assert again.status_code == 201, again.json()
    latest = (
        AuditLog.objects.filter(
            object_type="appointments.doctor_exception", object_id=r.json()["id"]
        )
        .order_by("-id")
        .first()
    )
    assert latest.action == "update"
    assert latest.before is not None  # an edit says what it was before
