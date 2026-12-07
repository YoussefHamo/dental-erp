"""The card expiry is a warning at the desk, never a closed door (Youssef, 7 Dec)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.appointments.tests.helpers import URL, book_body, give_hours, new_patient
from apps.patients.tests.helpers import client_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(make_user):
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor)
    return {"doctor": doctor, "reception": client_for(make_user), "make_user": make_user}


def book(world, patient):
    return world["reception"].post(URL, book_body(patient, world["doctor"]), format="json")


def test_an_expired_card_warns_and_still_books(world):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    patient = new_patient(world["make_user"], card_expiry=yesterday)
    response = book(world, patient)
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["status"] == "booked" and body["id"]
    assert [w["code"] for w in body["warnings"]] == ["card_expired"]
    assert yesterday in body["warnings"][0]["message_ar"]


def test_a_card_in_date_says_nothing(world):
    in_a_month = (date.today() + timedelta(days=30)).isoformat()
    patient = new_patient(world["make_user"], card_expiry=in_a_month)
    assert book(world, patient).json()["warnings"] == []


def test_no_card_on_file_says_nothing(world):
    patient = new_patient(world["make_user"])
    assert book(world, patient).json()["warnings"] == []


def test_the_desk_records_the_expiry_and_reads_it_back(world):
    patient = new_patient(world["make_user"])
    patched = world["reception"].patch(
        f"/api/v1/patients/{patient}/", {"card_expiry": "2027-03-31"}, format="json"
    )
    assert patched.status_code == 200, patched.json()
    assert patched.json()["card_expiry"] == "2027-03-31"
