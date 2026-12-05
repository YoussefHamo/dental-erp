"""The undo's in-app alerts (spec 03:44, 03:51; MONEY-RULES 37)."""

from __future__ import annotations

import pytest

from apps.chart.models import ToothEntry
from apps.core.models import Notification, UserPermission
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 740 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="نور الشريف", phone_raw=next(_phones))
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


@pytest.fixture
def completed(world, patient, priced_type):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": priced_type.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return ToothEntry.objects.get(pk=r.json()["id"])


def ask(client, entry, reason="السن الغلط"):
    return client.post(f"/api/v1/chart/entries/{entry.pk}/undo/", {"reason": reason}, format="json")


def kinds_for(user):
    return list(Notification.objects.filter(user=user).values_list("kind", flat=True))


def test_a_doctors_request_alerts_the_manager_and_the_owner(world, completed):
    ask(world["c"]["doctor"], completed)
    assert kinds_for(world["users"]["manager"]) == ["undo_requested"]
    assert kinds_for(world["users"]["owner"]) == ["undo_requested"]
    assert kinds_for(world["doctor"]) == []  # the requester is not alerted about their own ask


def test_a_reception_request_alerts_the_completing_doctor_and_the_owner(world, completed):
    ask(world["c"]["reception"], completed, "المريضة قالت ما اتعملش")
    assert kinds_for(world["doctor"]) == ["undo_requested"]
    assert kinds_for(world["users"]["owner"]) == ["undo_requested"]
    assert kinds_for(world["users"]["manager"]) == []


def test_the_requester_hears_the_decision_and_the_owner_hears_the_undo(world, completed):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    world["c"]["manager"].post(
        f"/api/v1/chart/undo-requests/{undo_id}/decide/", {"decision": "approve"}, format="json"
    )
    assert "undo_decided" in kinds_for(world["doctor"])
    # The sensitive-action alert (spec 03:51): the owner hears of the applied undo.
    assert "undo_applied" in kinds_for(world["users"]["owner"])
    # The approver is not told what they just did.
    assert "undo_applied" not in kinds_for(world["users"]["manager"])


def test_a_refusal_reaches_the_requester(world, completed):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    world["c"]["manager"].post(
        f"/api/v1/chart/undo-requests/{undo_id}/decide/",
        {"decision": "refuse", "note": "الإجراء اتعمل فعلا"},
        format="json",
    )
    row = Notification.objects.get(user=world["doctor"], kind="undo_decided")
    assert "رفض" in row.title_ar
    assert "undo_applied" not in kinds_for(world["users"]["owner"])


def test_a_direct_undo_still_alerts_the_owner(world, completed):
    UserPermission.objects.create(
        user=world["doctor"], codename="chart.undo_direct", effect="grant"
    )
    world["doctor"]._permission_codes = None
    ask(world["c"]["doctor"], completed, "اتسجلت غلط")
    assert "undo_applied" in kinds_for(world["users"]["owner"])
    # The actor is not alerted about their own act.
    assert "undo_applied" not in kinds_for(world["doctor"])


def test_notifications_are_private_to_their_person(world, completed):
    ask(world["c"]["doctor"], completed)
    r = world["c"]["manager"].get("/api/v1/notifications/")
    assert r.status_code == 200
    assert r.json()["unread"] == 1
    notif_id = r.json()["results"][0]["id"]
    assert r.json()["results"][0]["kind"] == "undo_requested"
    # Another person's row cannot be read through your session.
    assert world["c"]["reception"].get("/api/v1/notifications/").json()["unread"] == 0
    world["c"]["reception"].post(f"/api/v1/notifications/{notif_id}/read/")
    assert world["c"]["manager"].get("/api/v1/notifications/").json()["unread"] == 1
    ok = world["c"]["manager"].post(f"/api/v1/notifications/{notif_id}/read/")
    assert ok.status_code == 200
    assert world["c"]["manager"].get("/api/v1/notifications/").json()["unread"] == 0
