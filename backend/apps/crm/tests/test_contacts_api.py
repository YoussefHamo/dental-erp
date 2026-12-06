"""The CRM over HTTP: one branch's log, and the channel a person is allowed to answer."""

import pytest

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
