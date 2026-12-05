"""Undoing a completed procedure: the request half (MONEY-RULES 37, spec 04)."""

from __future__ import annotations

import pytest

from apps.chart.models import ToothEntry, UndoRequest, UndoStatus
from apps.chart.services import request_undo
from apps.core.errors import InvariantViolation, PermissionDeniedForRole, ValidationFailed
from apps.core.models import AuditLog
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 710 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="سلمى فؤاد", phone_raw=next(_phones))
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


def test_a_request_needs_a_reason(world, completed):
    with pytest.raises(ValidationFailed) as caught:
        request_undo(user=world["doctor"], entry=completed, reason="   ")
    assert caught.value.code == "undo_reason_required"
    assert not UndoRequest.objects.exists()


def test_a_reason_over_the_column_is_refused_rather_than_truncated(world, completed):
    with pytest.raises(ValidationFailed) as caught:
        request_undo(user=world["doctor"], entry=completed, reason="س" * 301)
    assert caught.value.code == "undo_reason_too_long"


def test_only_a_completed_procedure_can_be_asked_about(world, patient, priced_type):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "17",
            "procedure_type": priced_type.pk,
            "status": "planned",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    entry = ToothEntry.objects.get(pk=r.json()["id"])
    with pytest.raises(InvariantViolation) as caught:
        request_undo(user=world["doctor"], entry=entry, reason="اتعملت على السن الغلط")
    assert caught.value.code == "entry_not_completed"


def test_one_open_request_per_procedure(world, completed):
    first = request_undo(user=world["doctor"], entry=completed, reason="السن الغلط")
    assert first.status == UndoStatus.REQUESTED
    with pytest.raises(InvariantViolation) as caught:
        request_undo(user=world["users"]["reception"], entry=completed, reason="طلب تاني")
    assert caught.value.code == "undo_open"


def test_reception_can_ask_and_a_role_without_the_permission_cannot(world, completed, make_user):
    warehouse = make_user("warehouse", ["MI"])
    with pytest.raises(PermissionDeniedForRole):
        request_undo(user=warehouse, entry=completed, reason="مش من صلاحيتي")
    row = request_undo(user=world["users"]["reception"], entry=completed, reason="المريضة مشت")
    assert row.requested_by_id == world["users"]["reception"].pk
    assert row.branch_id == completed.branch_id


def test_the_request_is_audited_with_its_reason(world, completed):
    row = request_undo(user=world["doctor"], entry=completed, reason="اتعملت مرتين")
    audit = AuditLog.objects.get(action="chart.undo.request", object_id=str(row.pk))
    assert audit.actor_id == world["doctor"].pk
    assert "اتعملت مرتين" in str(audit.after)


def test_a_company_share_stops_the_request(world, completed):
    """A third party's money is never moved by a doctor's undo (MONEY-RULES 37)."""
    ToothEntry.objects.filter(pk=completed.pk).update(company_share_pt=60_000)
    completed.refresh_from_db()
    with pytest.raises(InvariantViolation) as caught:
        request_undo(user=world["doctor"], entry=completed, reason="الشركة دافعة")
    assert caught.value.code == "entry_company_share"
    assert not UndoRequest.objects.exists()


def test_an_adjustment_beside_the_freeze_stops_the_request(world, completed):
    from apps.insurance.models import EntryAdjustment

    EntryAdjustment.objects.create(
        entry=completed,
        company_share_delta_pt=-60_000,
        patient_share_delta_pt=60_000,
        reason="الشركة رفضت بعد الإكمال",
    )
    with pytest.raises(InvariantViolation) as caught:
        request_undo(user=world["doctor"], entry=completed, reason="الشركة رفضت")
    assert caught.value.code == "entry_company_share"
