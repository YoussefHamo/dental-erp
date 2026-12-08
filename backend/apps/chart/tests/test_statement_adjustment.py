"""A decision that lands after the completion shows on the patient's statement (rule 35).

The balance adds the patient's share of the delta beside the frozen snapshot; the statement has to
carry it too, as its own row, or a late approval would change what he owes without ever appearing.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from apps.appointments.services.schedule import CAIRO
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.statement import patient_statement
from apps.chart.tests.test_undo_money import complete, draft_before_completion
from apps.insurance.models import EntryAdjustment
from apps.patients.models import Patient
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db


@pytest.fixture
def patient(world):
    body = payload(full_name="هالة سامي", phone_raw="0122 720 0002")
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def test_a_late_decision_shows_as_its_own_row(world, patient, priced_type):
    # A draft the desk was building, so the completion joins it instead of issuing its own bill:
    # this is the "no issued line" case the balance adds the delta for.
    draft_before_completion(world, patient)
    entry = complete(world, patient, priced_type, tooth="16")
    EntryAdjustment.objects.create(
        entry=entry,
        patient_share_delta_pt=50_000,
        company_share_delta_pt=-50_000,
        reason="موافقة متأخرة",
        applied_by=world["users"]["auditor"],
        created_by=world["users"]["auditor"],
    )

    data = patient_statement(patient)

    assert [r["kind"] for r in data["rows"]] == ["charge", "adjustment"]
    adjustment = data["rows"][1]
    assert adjustment["amount_pt"] == 50_000
    # The statement dates its rows by the clinic's day, not by UTC: between midnight and 2am in
    # Cairo those are two different dates (Main, 7 Dec).
    assert adjustment["date"] == datetime.now(CAIRO).date().isoformat()
    assert [r["balance_pt"] for r in data["rows"]] == [300_000, 350_000]
    assert data["totals"]["remaining_pt"] == 350_000
    assert data["totals"]["remaining_pt"] == patient_balance_pt(
        world["users"]["owner"], Patient.objects.get(pk=patient).pk
    )
