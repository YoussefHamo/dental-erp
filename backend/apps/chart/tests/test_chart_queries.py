"""What the chart list costs the database (reviewer, 7 Dec).

The band work read the last answer twice a row, plus the frozen money, the adjustments, the price
and the patient: eleven queries per procedure. These tests pin the fix - the same screen at one
procedure and at many - and check that the colours read in bulk are the colours the single read
gives, so a prefetch can never quietly paint a different chart.
"""

from __future__ import annotations

from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.billing.models import Procedure, ProcedurePrice
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry, set_entry_status
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    Company,
    CompanyKind,
    EntryAdjustment,
)
from apps.insurance.services.approvals import claim_band, claim_status_of
from apps.patients.models import Patient
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0124 500 {n:04d}" for n in range(1000, 9999))
TEETH = ["16", "17", "18", "26", "27", "28", "36", "37", "38", "46", "47", "48"]


@pytest.fixture
def world(billing_world):  # noqa: F811
    return billing_world


@pytest.fixture
def ctype(world):
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=300_000,
        effective_from=date(2026, 6, 1),
    )
    kind, _ = ProcedureType.objects.get_or_create(
        code="composite1",
        defaults={"name_ar": "كمبوزيت كلاس 1", "color": "#2563EB", "sort": 0},
    )
    ProcedureType.objects.filter(pk=kind.pk).update(billing_procedure=procedure)
    kind.refresh_from_db()
    return kind


def corporate_patient(world, coverage="80.00"):
    """A price-list company patient: 2500.00 for this procedure."""
    company = Company.objects.create(name="شركة قياس", kind=CompanyKind.PRICE_LIST)
    ProcedurePrice.objects.create(
        procedure=Procedure.objects.get(pk=world["procs"]["FILL"]),
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    body = payload(
        full_name="قياس محمد علي",
        phone_raw=next(_phones),
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0001",
        coverage_percent=coverage,
    )
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return company, Patient.objects.get(pk=r.json()["id"])


def chart_queries(client, patient) -> int:
    with CaptureQueriesContext(connection) as caught:
        r = client.get(f"/api/v1/patients/{patient.pk}/chart/")
        assert r.status_code == 200, r.json()
    return len(caught)


def answered_entries(world, ctype, patient, teeth, status, amount=200_000):
    for tooth in teeth:
        entry = record_entry(
            user=world["doctor"],
            patient=patient,
            dentition="permanent",
            tooth=tooth,
            procedure_type_id=ctype.pk,
            status="planned",
        )
        ApprovalRequest.objects.create(
            patient=patient,
            entry=entry,
            company=patient.company,
            status=status,
            requested_amount_pt=200_000,
            approved_amount_pt=None if status == ApprovalStatus.REQUESTED else amount,
        )


def test_the_chart_list_costs_the_same_at_many_procedures_as_at_one(world, ctype):
    """Eleven queries a row became none: the list does not grow with the patient's chart."""
    _, patient = corporate_patient(world)
    answered_entries(world, ctype, patient, TEETH[:1], ApprovalStatus.APPROVED)
    one = chart_queries(world["c"]["reception"], patient)
    answered_entries(world, ctype, patient, TEETH[1:11], ApprovalStatus.APPROVED)
    ten = chart_queries(world["c"]["reception"], patient)
    assert ten - one <= 2, f"1 entry {one} queries, 11 entries {ten}: the list still asks per row"


def test_the_colours_read_in_bulk_are_the_colours_read_one_by_one(world, ctype):
    """A prefetch that painted a different chart would be worse than the queries."""
    company, patient = corporate_patient(world)
    cash = Patient.objects.create(
        full_name="نقدي محمد علي",
        phone_raw=next(_phones),
        payer_type="cash",
        branch=world["branch"],
        created_by=world["doctor"],
        updated_by=world["doctor"],
    )
    # nobody asked, asked and waiting, a share, the whole price, a rejection
    answered_entries(world, ctype, patient, ["16"], ApprovalStatus.REQUESTED)
    answered_entries(world, ctype, patient, ["17"], ApprovalStatus.APPROVED, amount=200_000)
    answered_entries(world, ctype, patient, ["18"], ApprovalStatus.APPROVED, amount=250_000)
    answered_entries(world, ctype, patient, ["26"], ApprovalStatus.REJECTED, amount=0)
    no_request = record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="27",
        procedure_type_id=ctype.pk,
        status="planned",
    )
    # a completed one whose late answer edited the total, so the band reads the adjustments
    edited = record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="28",
        procedure_type_id=ctype.pk,
        status="planned",
    )
    ApprovalRequest.objects.create(
        patient=patient,
        entry=edited,
        company=company,
        status=ApprovalStatus.APPROVED,
        requested_amount_pt=250_000,
        approved_amount_pt=250_000,
    )
    set_entry_status(user=world["doctor"], entry=edited, status="completed")
    late = ApprovalRequest.objects.create(
        patient=patient,
        entry=edited,
        company=company,
        status=ApprovalStatus.APPROVED,
        requested_amount_pt=250_000,
        approved_amount_pt=180_000,
        total_override_pt=300_000,
    )
    EntryAdjustment.objects.create(
        entry=edited,
        approval=late,
        gross_delta_pt=50_000,
        company_share_delta_pt=-70_000,
        patient_share_delta_pt=120_000,
        created_by=world["doctor"],
    )
    # and a cash procedure, which has no claim to colour
    record_entry(
        user=world["doctor"],
        patient=cash,
        dentition="permanent",
        tooth="16",
        procedure_type_id=ctype.pk,
        status="planned",
    )

    rows = world["c"]["reception"].get(f"/api/v1/patients/{patient.pk}/chart/").json()["entries"]
    assert len(rows) == 6
    bands = {}
    for row in rows:
        entry = edited.__class__.objects.get(pk=row["id"])
        assert row["claim_status"] == claim_status_of(entry)
        assert row["claim_band"] == claim_band(entry)
        bands[row["tooth"]] = row["claim_band"]
    assert bands == {
        "16": "waiting",
        "17": "share",
        "18": "full",
        "26": "rejected",
        "27": "none",
        "28": "share",
    }
    assert no_request.pk in {row["id"] for row in rows}

    cash_rows = world["c"]["reception"].get(f"/api/v1/patients/{cash.pk}/chart/").json()["entries"]
    assert [(r["claim_status"], r["claim_band"]) for r in cash_rows] == [(None, None)]
