"""The undo endpoints: request, queue, decide, cancel (MONEY-RULES 37, spec 03-04)."""

from __future__ import annotations

import pytest

from apps.chart.models import ToothEntry, UndoRequest
from apps.core.models import UserPermission
from apps.core.tests.helpers import logged_in_client
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 730 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="كريم عادل", phone_raw=next(_phones))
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


def decide(client, undo_id, decision="approve", note=""):
    return client.post(
        f"/api/v1/chart/undo-requests/{undo_id}/decide/",
        {"decision": decision, "note": note},
        format="json",
    )


def test_the_happy_path_end_to_end(world, completed):
    r = ask(world["c"]["doctor"], completed)
    assert r.status_code == 201, r.json()
    assert r.json()["status"] == "requested"
    assert r.json()["applied_at"] is None
    undo_id = r.json()["id"]
    d = decide(world["c"]["manager"], undo_id)
    assert d.status_code == 200, d.json()
    assert d.json()["status"] == "approved"
    assert d.json()["applied_at"] is not None
    completed.refresh_from_db()
    assert completed.status == "planned"


def test_a_direct_holder_applies_at_once_with_a_reason_and_the_audit(world, completed):
    r = ask(world["c"]["owner"], completed, "اتسجلت على المريضة الغلط")
    assert r.status_code == 201, r.json()
    assert r.json()["direct"] is True
    assert r.json()["status"] == "approved"
    completed.refresh_from_db()
    assert completed.status == "planned"


def test_a_doctor_cannot_answer_a_doctors_request(world, completed, make_user):
    other = logged_in_client(make_user("doctor", ["MI"]))
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    r = decide(other, undo_id)
    assert r.status_code == 403
    UndoRequest.objects.get(pk=undo_id, status="requested")


def test_a_refused_request_can_be_asked_again(world, completed):
    row = ask(world["c"]["doctor"], completed).json()
    r = decide(world["c"]["owner"], row["id"], "refuse", "مش مقنع")
    assert r.status_code == 200  # the owner is not this request's requester
    assert UndoRequest.objects.get(pk=row["id"]).status == "refused"
    again = ask(world["c"]["doctor"], completed, "محاولة تانية")
    assert again.status_code == 201


def test_the_requester_never_decides_their_own_request(world, completed):
    # A manager who requests cannot approve it, even holding chart.undo_approve.
    from apps.chart.services import decide_undo, request_undo
    from apps.core.errors import PermissionDeniedForRole

    undo = request_undo(user=world["users"]["manager"], entry=completed, reason="المدير بيطلب")
    with pytest.raises(PermissionDeniedForRole):
        decide_undo(user=world["users"]["manager"], undo=undo, approve=True, note="")


def test_reception_request_is_confirmed_by_the_completing_doctor(world, completed):
    r = ask(world["c"]["reception"], completed, "المريضة قالت الإجراء ما اتعملش")
    assert r.status_code == 201, r.json()
    undo_id = r.json()["id"]
    # A manager answering a reception request is refused: it is the clinical fact.
    assert decide(world["c"]["manager"], undo_id).status_code == 403
    d = decide(world["c"]["doctor"], undo_id)
    assert d.status_code == 200, d.json()
    assert d.json()["status"] == "approved"


def test_another_doctor_cannot_confirm_while_the_completer_is_active(world, completed, make_user):
    other = logged_in_client(make_user("doctor", ["MI"]))
    undo_id = ask(world["c"]["reception"], completed, "المريضة قالت ما اتعملش").json()["id"]
    r = decide(other, undo_id)
    assert r.status_code == 403


def test_an_inactive_completer_delegates_to_any_doctor_of_the_branch(world, completed, make_user):
    undo_id = ask(world["c"]["reception"], completed, "المريضة قالت ما اتعملش").json()["id"]
    world["doctor"].is_active = False
    world["doctor"].save(update_fields=["is_active"])
    other_user = make_user("doctor", ["MI"])
    other = logged_in_client(other_user)
    d = decide(other, undo_id)
    assert d.status_code == 200, d.json()
    assert d.json()["status"] == "approved"


def test_refuse_needs_a_note_and_keeps_the_entry(world, completed):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    r = decide(world["c"]["manager"], undo_id, "refuse", "")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "undo_decision_note_required"
    ok = decide(world["c"]["manager"], undo_id, "refuse", "الإجراء اتعمل فعلا")
    assert ok.status_code == 200
    completed.refresh_from_db()
    assert completed.status == "completed"
    assert completed.gross_pt == 300_000


def test_cancel_is_the_requesters_only(world, completed):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    r = world["c"]["manager"].post(f"/api/v1/chart/undo-requests/{undo_id}/cancel/")
    assert r.status_code == 403
    ok = world["c"]["doctor"].post(f"/api/v1/chart/undo-requests/{undo_id}/cancel/")
    assert ok.status_code == 200
    assert ok.json()["status"] == "cancelled"
    # A cancelled request frees the entry for a fresh one.
    again = ask(world["c"]["doctor"], completed, "سبب جديد")
    assert again.status_code == 201


def test_the_queue_lists_open_requests_with_can_decide(world, completed):
    ask(world["c"]["doctor"], completed)
    r = world["c"]["manager"].get("/api/v1/chart/undo-requests/")
    assert r.status_code == 200
    rows = r.json()["results"]
    assert len(rows) == 1
    assert rows[0]["status"] == "requested"
    assert rows[0]["can_decide"] is True
    assert rows[0]["reason"] == "السن الغلط"
    # The requester sees it but cannot decide it.
    own = world["c"]["doctor"].get("/api/v1/chart/undo-requests/?mine=1")
    assert own.json()["results"][0]["can_decide"] is False


def test_out_of_branch_is_a_404(world, completed, make_user):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    outsider = logged_in_client(make_user("branch_manager", ["SM"]))
    assert decide(outsider, undo_id).status_code == 404
    assert outsider.get("/api/v1/chart/undo-requests/").json()["results"] == []


def test_the_entry_carries_its_undo_on_the_chart(world, patient, completed):
    undo_id = ask(world["c"]["doctor"], completed, "اتسجلت غلط").json()["id"]
    decide(world["c"]["manager"], undo_id)
    r = world["c"]["doctor"].get(f"/api/v1/patients/{patient}/chart/")
    assert r.status_code == 200
    entry = next(e for e in r.json()["entries"] if e["id"] == completed.pk)
    assert entry["status"] == "planned"
    assert entry["undo"]["status"] == "approved"
    assert entry["undo"]["reason"] == "اتسجلت غلط"
    assert entry["undo"]["requested_by"]["id"] == world["doctor"].pk
    assert entry["undo"]["decided_by"]["id"] == world["users"]["manager"].pk
    assert entry["undo"]["applied_at"] is not None


def test_a_granted_doctor_undoes_directly(world, completed):
    UserPermission.objects.create(
        user=world["doctor"], codename="chart.undo_direct", effect="grant"
    )
    world["doctor"]._permission_codes = None
    r = ask(world["c"]["doctor"], completed, "السن الغلط")
    assert r.status_code == 201, r.json()
    assert r.json()["direct"] is True
    assert r.json()["status"] == "approved"


def test_the_waiting_line_names_its_decider(world, patient, completed):
    # A clinician's request waits on the branch manager; the chart tells the manager "your reply".
    ask(world["c"]["doctor"], completed)
    r = world["c"]["manager"].get(f"/api/v1/patients/{patient}/chart/")
    undo = next(e for e in r.json()["entries"] if e["id"] == completed.pk)["undo"]
    assert undo["waiting_on"]["id"] == world["users"]["manager"].pk
    assert undo["can_decide"] is True
    # The requester reads the same line as somebody else's job.
    own = world["c"]["doctor"].get(f"/api/v1/patients/{patient}/chart/")
    own_undo = next(e for e in own.json()["entries"] if e["id"] == completed.pk)["undo"]
    assert own_undo["can_decide"] is False
    assert own_undo["waiting_on"]["id"] == world["users"]["manager"].pk


def test_a_reception_request_waits_on_the_completer(world, patient, completed):
    ask(world["c"]["reception"], completed)
    r = world["c"]["manager"].get(f"/api/v1/patients/{patient}/chart/")
    undo = next(e for e in r.json()["entries"] if e["id"] == completed.pk)["undo"]
    assert undo["waiting_on"]["id"] == world["doctor"].pk
    # The completer's own read says the reply is his.
    own = world["c"]["doctor"].get(f"/api/v1/patients/{patient}/chart/")
    assert (
        next(e for e in own.json()["entries"] if e["id"] == completed.pk)["undo"]["can_decide"]
        is True
    )


def test_the_queue_card_carries_the_patient_and_branch_names(world, completed):
    ask(world["c"]["doctor"], completed)
    row = world["c"]["manager"].get("/api/v1/chart/undo-requests/").json()["results"][0]
    assert row["patient_name"] == "كريم عادل"
    assert row["branch_name"]
    assert row["waiting_on"]["id"] == world["users"]["manager"].pk


def test_an_approval_keeps_the_deciders_note(world, completed):
    undo_id = ask(world["c"]["doctor"], completed).json()["id"]
    d = decide(world["c"]["manager"], undo_id, "approve", "اتأكدت من الدكتور")
    assert d.status_code == 200, d.json()
    row = UndoRequest.objects.get(pk=undo_id)
    assert row.status == "approved"
    assert row.decision_note == "اتأكدت من الدكتور"
