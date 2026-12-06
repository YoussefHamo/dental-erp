"""The CRM over HTTP: one branch's log, and the channel a person is allowed to answer."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.models import Branch, User, UserPermission
from apps.core.permissions_registry import P
from apps.core.tests.helpers import logged_in_client
from apps.crm.models import ContactLog
from apps.patients.tests.helpers import payload

URL = "/api/v1/crm/contacts/"


def _grant(user, *codes):
    for code in codes:
        UserPermission.objects.create(user=user, codename=code, effect="grant")
    return User.objects.get(pk=user.pk)


@pytest.fixture
def world(make_user):
    mi = _grant(make_user("reception", ["MI"]), P.CRM_CALL_CENTRE)
    sm = _grant(make_user("reception", ["SM"]), P.CRM_CALL_CENTRE)
    registrar = logged_in_client(make_user("reception", ["MI"]))
    patient = registrar.post("/api/v1/patients/", payload(), format="json").json()["id"]
    return {
        "mi": logged_in_client(mi),
        "sm": logged_in_client(sm),
        "patient": patient,
        "MI": Branch.objects.get(code="MI").pk,
        "SM": Branch.objects.get(code="SM").pk,
    }


def body(world, **over):
    base = {
        "patient": world["patient"],
        "channel": "call",
        "direction": "in",
        "outcome": "inquiry",
        "note": "سأل عن التكلفة",
        "branch": world["MI"],
    }
    base.update(over)
    return base


def test_the_log_shows_only_this_branchs_contacts(world):
    mine = world["mi"].post(URL, body(world), format="json")
    assert mine.status_code == 201, mine.json()
    theirs = world["sm"].post(URL, body(world, branch=world["SM"]), format="json")
    assert theirs.status_code == 201, theirs.json()

    seen_mi = world["mi"].get(f"{URL}?branch={world['MI']}").json()["results"]
    seen_sm = world["sm"].get(f"{URL}?branch={world['SM']}").json()["results"]
    assert [row["id"] for row in seen_mi] == [mine.json()["id"]]
    assert [row["id"] for row in seen_sm] == [theirs.json()["id"]]
    # Same patient behind both rows.
    assert seen_mi[0]["patient"]["id"] == seen_sm[0]["patient"]["id"] == world["patient"]
    assert ContactLog.objects.count() == 2


def test_another_branch_is_not_found_not_refused(world):
    assert world["mi"].get(f"{URL}?branch={world['SM']}").status_code == 404
    assert world["mi"].post(URL, body(world, branch=world["SM"]), format="json").status_code == 404


def test_a_channel_needs_its_capability(world):
    refused = world["mi"].post(URL, body(world, channel="whatsapp"), format="json")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "crm_channel_not_allowed"


def test_a_booking_or_a_complaint_must_exist_before_it_is_linked(world):
    booking = world["mi"].post(URL, body(world, outcome="booking"), format="json")
    assert booking.status_code == 409 and booking.json()["error"]["code"] == "crm_booking_required"
    complaint = world["mi"].post(URL, body(world, outcome="complaint"), format="json")
    assert (
        complaint.status_code == 409
        and complaint.json()["error"]["code"] == "crm_complaint_required"
    )


def test_the_day_is_three_counts_and_nothing_else(world, make_user):
    """The report: contacts per person per channel, bookings that came through the CRM, open
    complaints. A booking made at the desk is not a CRM booking."""
    assert world["mi"].post(URL, body(world), format="json").status_code == 201
    assert world["sm"].post(URL, body(world, branch=world["SM"]), format="json").status_code == 201

    doctor = make_user("doctor", ["MI"])
    day = timezone.localdate()
    start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
    Appointment.objects.create(
        branch_id=world["MI"],
        patient_id=world["patient"],
        doctor=doctor,
        start=start,
        end=start + timedelta(minutes=30),
        source="call_centre",
    )
    Appointment.objects.create(
        branch_id=world["MI"],
        patient_id=world["patient"],
        doctor=doctor,
        start=start + timedelta(hours=1),
        end=start + timedelta(hours=1, minutes=30),
    )

    summary = world["mi"].get(f"/api/v1/crm/today/?branch={world['MI']}").json()
    assert summary["date"] == day.isoformat()
    assert [row["count"] for row in summary["contacts"]] == [1]
    assert summary["contacts"][0]["channel"] == "call"
    assert summary["bookings"] == {"count": 1, "call_centre": 1, "moderation": 0}
    assert summary["open_complaints"] == 0
