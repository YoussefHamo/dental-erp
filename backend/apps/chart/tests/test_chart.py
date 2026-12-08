"""The dental chart: record a procedure on a tooth with no form, statuses, tooth state, scoping."""

from __future__ import annotations

import pytest

from apps.billing.tests.helpers import code_of
from apps.chart.models import ToothConditionRow, ToothEntry
from apps.core.tests.helpers import logged_in_client


def url(patient_id: int) -> str:
    return f"/api/v1/patients/{patient_id}/chart/"


def record(world, ctype, who="doctor", **extra):
    body = {"dentition": "permanent", "tooth": "16", "procedure_type": ctype.pk, **extra}
    return world["c"][who].post(url(world["patient"]) + "entries/", body, format="json")


def test_chart_returns_types_and_empty_entries(world, ctype):
    r = world["c"]["reception"].get(url(world["patient"]))
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["entries"] == []
    assert any(t["code"] == "composite1" for t in body["procedure_types"])
    assert all(t["color"].startswith("#") and len(t["color"]) == 7 for t in body["procedure_types"])
    assert {c["value"] for c in body["choices"]["statuses"]} == {
        "planned",
        "in_progress",
        "completed",
        "completed_outside",
    }


def test_doctor_records_a_procedure_with_no_form(world, ctype):
    r = record(world, ctype)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["tooth"] == "16" and body["status"] == "planned"
    assert body["procedure_type"]["code"] == "composite1"
    assert body["doctor"]["id"] == world["doctor"].pk
    entry = ToothEntry.objects.get(pk=body["id"])
    assert entry.branch_id == world["branch"].pk
    assert entry.surface == "whole"


def test_reception_reads_but_does_not_write_the_chart(world, ctype):
    assert world["c"]["reception"].get(url(world["patient"])).status_code == 200
    r = record(world, ctype, who="reception")
    assert r.status_code == 403


def test_only_the_doctor_marks_completed(world, priced_type):
    entry_id = record(world, priced_type).json()["id"]
    patch = f"/api/v1/chart/entries/{entry_id}/"
    assert (
        world["c"]["doctor"].patch(patch, {"status": "in_progress"}, format="json").status_code
        == 200
    )
    manager = world["c"]["manager"].patch(patch, {"status": "completed"}, format="json")
    assert manager.status_code == 403
    assert code_of(manager) == "permission_denied"
    assert (
        world["c"]["doctor"].patch(patch, {"status": "completed"}, format="json").status_code == 200
    )
    assert ToothEntry.objects.get(pk=entry_id).status == "completed"


def test_a_tooth_must_exist_in_its_dentition(world, ctype):
    for tooth, dentition in (("19", "permanent"), ("18", "primary"), ("x6", "permanent")):
        r = record(world, ctype, tooth=tooth, dentition=dentition)
        assert r.status_code == 400, (tooth, dentition, r.json())
        assert code_of(r) == "bad_tooth"


def test_arabic_indic_digits_are_not_a_tooth(world, ctype):
    r = record(world, ctype, tooth="١٦")
    assert r.status_code == 400, r.json()
    assert code_of(r) == "bad_tooth"


def test_leaving_completed_is_the_money_sides_call_too(world, priced_type):
    """Who may take an entry back out of completed: the doctor (chart.complete), the manager and the
    company reviewer (chart.uncomplete), and not the desk that holds neither (Youssef, 8 Dec).

    The completion bills the procedure, and a bill is what stops an entry leaving completed (the
    test below pins that), so the bill is voided first: this test is about the permission, not
    about the invoice."""
    from apps.billing.services.invoices import void
    from apps.chart.services import set_entry_status
    from apps.core.errors import PermissionDeniedForRole

    entry_id = record(world, priced_type).json()["id"]
    patch = f"/api/v1/chart/entries/{entry_id}/"
    assert (
        world["c"]["doctor"].patch(patch, {"status": "completed"}, format="json").status_code == 200
    )
    entry = ToothEntry.objects.get(pk=entry_id)
    void(
        user=world["users"]["owner"],
        invoice_id=entry.invoice_line.invoice_id,
        reason="خطأ في السن",
    )
    # The desk takes money but takes no procedure back: it holds neither right.
    entry.refresh_from_db()
    with pytest.raises(PermissionDeniedForRole):
        set_entry_status(user=world["users"]["reception"], entry=entry, status="planned")
    assert ToothEntry.objects.get(pk=entry_id).status == "completed"
    # The manager holds chart.uncomplete and not chart.complete, and that is enough.
    assert (
        world["c"]["manager"].patch(patch, {"status": "planned"}, format="json").status_code == 200
    )
    assert ToothEntry.objects.get(pk=entry_id).status == "planned"


def test_a_billed_completion_is_not_the_doctors_to_take_back(world, priced_type):
    """A completion now issues its own bill, and an issued bill is corrected by an undo request.

    The entry stays completed and keeps its line: a mis-click in the chair is fixed on the invoice
    (MONEY-RULES 37), not by quietly taking the charge back off it."""
    from apps.billing.models import Invoice, InvoiceStatus

    entry_id = record(world, priced_type).json()["id"]
    patch = f"/api/v1/chart/entries/{entry_id}/"
    done = world["c"]["doctor"].patch(patch, {"status": "completed"}, format="json")
    assert done.status_code == 200, done.content
    entry = ToothEntry.objects.get(pk=entry_id)
    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    assert bill.status == InvoiceStatus.ISSUED and bill.number
    back = world["c"]["doctor"].patch(patch, {"status": "planned"}, format="json")
    assert back.status_code == 409 and code_of(back) == "entry_invoiced"
    entry.refresh_from_db()
    assert entry.status == "completed" and entry.invoice_line_id is not None
    assert bill.lines.filter(is_deleted=False).count() == 1


def test_a_planned_entry_by_the_owner_has_no_doctor(world, ctype):
    r = record(world, ctype, who="owner")
    assert r.status_code == 201, r.json()
    assert r.json()["doctor"] is None
    assert ToothEntry.objects.get(pk=r.json()["id"]).doctor_id is None


def test_primary_teeth_are_a_to_e_only(world, ctype):
    ok = record(world, ctype, dentition="primary", tooth="55")
    assert ok.status_code == 201, ok.json()
    assert record(world, ctype, dentition="primary", tooth="56").status_code == 400


def test_another_branch_cannot_see_or_write_the_chart(world, ctype, make_user):
    outsider = logged_in_client(make_user("doctor", ["AG"]))
    assert outsider.get(url(world["patient"])).status_code == 404
    r = outsider.post(
        url(world["patient"]) + "entries/",
        {"dentition": "permanent", "tooth": "16", "procedure_type": ctype.pk},
        format="json",
    )
    assert r.status_code == 404


def test_tooth_state_is_set_and_cleared(world):
    put = url(world["patient"]) + "tooth/"
    body = {"dentition": "permanent", "tooth": "26", "condition": "missing"}
    r = world["c"]["doctor"].put(put, body, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["condition"]["condition"] == "missing"
    assert ToothConditionRow.objects.filter(patient_id=world["patient"], tooth="26").count() == 1
    cleared = world["c"]["doctor"].put(put, {**body, "condition": ""}, format="json")
    assert cleared.status_code == 200
    assert cleared.json()["condition"] is None
    assert ToothConditionRow.objects.filter(patient_id=world["patient"], tooth="26").count() == 0
    chart = world["c"]["doctor"].get(url(world["patient"])).json()
    assert chart["tooth_conditions"] == []


def test_unknown_procedure_type_is_rejected(world, ctype):
    r = record(world, ctype, procedure_type=999999)
    assert r.status_code == 400
    assert code_of(r) == "bad_procedure_type"


def plan(world, who="doctor", title="خطة أولى", **extra):
    return world["c"][who].post(
        f"/api/v1/patients/{world['patient']}/plans/", {"title": title, **extra}, format="json"
    )


def test_the_doctor_writes_a_plan_and_reception_records_consent(world, ctype):
    r = plan(world)
    assert r.status_code == 201, r.json()
    plan_id = r.json()["id"]
    assert r.json()["status"] == "proposed"
    assert plan(world, who="reception").status_code == 403
    accepted = world["c"]["reception"].post(f"/api/v1/plans/{plan_id}/accept/")
    assert accepted.status_code == 200, accepted.json()
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["accepted_by"]["id"] == world["users"]["reception"].pk
    # a second acceptance is refused: consent is recorded once
    assert world["c"]["reception"].post(f"/api/v1/plans/{plan_id}/accept/").status_code == 400


def test_accepting_one_plan_supersedes_the_other(world):
    first = plan(world, title="خطة أ").json()["id"]
    second = plan(world, title="خطة ب").json()["id"]
    assert world["c"]["reception"].post(f"/api/v1/plans/{first}/accept/").status_code == 200
    assert world["c"]["reception"].post(f"/api/v1/plans/{second}/accept/").status_code == 200
    listing = world["c"]["doctor"].get(f"/api/v1/patients/{world['patient']}/plans/").json()
    statuses = {p["id"]: p["status"] for p in listing["results"]}
    assert statuses == {first: "superseded", second: "accepted"}


def test_entries_carry_their_plan_and_the_plan_summarises_them(world, ctype):
    plan_id = plan(world).json()["id"]
    r = record(world, ctype, plan=plan_id)
    assert r.status_code == 201, r.json()
    listing = world["c"]["doctor"].get(f"/api/v1/patients/{world['patient']}/plans/").json()
    row = next(p for p in listing["results"] if p["id"] == plan_id)
    assert row["summary"]["count"] == 1
    assert row["summary"]["teeth"] == ["16"]
    assert row["summary"]["types"] == ["كمبوزيت كلاس 1"]


def test_a_plan_from_another_patient_is_refused(world, ctype):
    plan_id = plan(world).json()["id"]
    other = (
        world["c"]["reception"]
        .post(
            "/api/v1/patients/",
            {
                "full_name": "سلمى فؤاد",
                "phone_raw": "0111 530 9911",
                "gender": "female",
                "birth_date": "1990-03-04",
            },
            format="json",
        )
        .json()["id"]
    )
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{other}/chart/entries/",
        {"dentition": "permanent", "tooth": "16", "procedure_type": ctype.pk, "plan": plan_id},
        format="json",
    )
    assert r.status_code == 400
    assert code_of(r) == "bad_plan"


def test_only_the_doctor_writes_a_plan_by_default(world):
    """The manager has no `plans.write`; the owner holds every permission, so it is not refused."""
    assert plan(world, who="manager").status_code == 403
    assert plan(world, who="owner").status_code == 201


def test_an_accepted_plan_is_frozen(world, ctype):
    plan_id = plan(world).json()["id"]
    assert world["c"]["reception"].post(f"/api/v1/plans/{plan_id}/accept/").status_code == 200
    r = record(world, ctype, plan=plan_id)
    assert r.status_code == 400, r.json()
    assert code_of(r) == "plan_not_open"
