"""The dental chart: record a procedure on a tooth with no form, statuses, tooth state, scoping."""

from __future__ import annotations

import pytest

from apps.billing.tests.helpers import code_of
from apps.chart.models import ProcedureType, ToothConditionRow, ToothEntry
from apps.core.tests.helpers import logged_in_client


@pytest.fixture
def ctype(db):
    return ProcedureType.objects.get(code="composite1")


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


def test_only_the_doctor_marks_completed(world, ctype):
    entry_id = record(world, ctype).json()["id"]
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


def test_leaving_completed_is_the_doctor_call_too(world, ctype):
    entry_id = record(world, ctype).json()["id"]
    patch = f"/api/v1/chart/entries/{entry_id}/"
    assert (
        world["c"]["doctor"].patch(patch, {"status": "completed"}, format="json").status_code == 200
    )
    assert (
        world["c"]["manager"].patch(patch, {"status": "planned"}, format="json").status_code == 403
    )
    assert (
        world["c"]["doctor"].patch(patch, {"status": "planned"}, format="json").status_code == 200
    )
    assert ToothEntry.objects.get(pk=entry_id).status == "planned"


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
