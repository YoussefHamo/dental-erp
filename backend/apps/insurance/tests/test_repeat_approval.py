"""The same procedure on the same tooth in a later visit needs the company's word again.

Youssef, 5 Dec: the doctor is told a previous approval on that tooth exists, with its date, and
chooses. Approving asks the reviewer again and the procedure waits; cancelling records nothing.
A different procedure on the same tooth is none of our business.
"""

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.chart.services import record_entry
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import ApprovalStatus
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    company_patient,
    decide,
)
from apps.patients.models import Patient

world = billing_world


@pytest.fixture
def priced_type(world):
    """A chart procedure type that carries the FILL price at the doctor's grade."""
    from datetime import date

    from apps.billing.models import Procedure, ProcedurePrice
    from apps.chart.models import ProcedureType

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


@pytest.fixture
def doctor_client(world):
    return logged_in_client(world["doctor"])


pytestmark = pytest.mark.django_db


@pytest.fixture
def reviewer(make_user):
    return logged_in_client(make_user("insurance_auditor", ["MI"]))


def approved_once(world, priced_type, patient_id, tooth="16"):
    """One procedure on that tooth, asked and answered by the reviewer."""
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth=tooth,
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    r = world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/")
    assert r.status_code == 201, r.json()
    return entry, r.json()["id"]


def prior(world, patient_id, procedure_type, tooth="16"):
    return world["c"]["reception"].get(
        f"/api/v1/patients/{patient_id}/chart/prior-approval/",
        {"tooth": tooth, "procedure_type": procedure_type},
    )


def test_a_previous_approval_on_the_same_procedure_is_reported_with_its_date(
    world, priced_type, reviewer
):
    _, patient_id = company_patient(world)
    _, request_id = approved_once(world, priced_type, patient_id)
    assert decide(reviewer, request_id, status="approved").status_code == 200

    r = prior(world, patient_id, priced_type.pk)
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["found"] is True
    assert body["status"] == ApprovalStatus.APPROVED
    assert body["decided_on"]  # the date the doctor is shown
    assert body["company"]


def test_a_different_procedure_on_the_same_tooth_is_not_our_business(world, priced_type, reviewer):
    from apps.chart.models import ProcedureType

    _, patient_id = company_patient(world)
    _, request_id = approved_once(world, priced_type, patient_id)
    assert decide(reviewer, request_id, status="approved").status_code == 200

    other = ProcedureType.objects.create(
        code="rct_other",
        name_ar="علاج عصب",
        color="#D97706",
        billing_procedure_id=world["procs"]["RCT"],
    )
    r = prior(world, patient_id, procedure_type=other.pk)
    assert r.status_code == 200
    assert r.json()["found"] is False


def test_a_rejection_is_not_something_to_warn_about(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    _, request_id = approved_once(world, priced_type, patient_id)
    assert decide(reviewer, request_id, status="rejected", reason="مش مغطى").status_code == 200
    assert prior(world, patient_id, priced_type.pk).json()["found"] is False


def test_the_doctor_approves_and_the_new_procedure_waits(
    world, priced_type, reviewer, doctor_client
):
    _, patient_id = company_patient(world)
    _, first = approved_once(world, priced_type, patient_id)
    assert decide(reviewer, first, status="approved").status_code == 200

    # The second visit: the same procedure on the same tooth, and the doctor chooses to ask.
    r = doctor_client.post(
        f"/api/v1/patients/{patient_id}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": priced_type.pk,
            "status": "planned",
            "ask_approval": True,
        },
        format="json",
    )
    assert r.status_code == 201, r.content
    entry_id = r.json()["id"]
    chart = doctor_client.get(f"/api/v1/patients/{patient_id}/chart/").json()
    row = next(e for e in chart["entries"] if e["id"] == entry_id)
    assert row["claim_status"] == ApprovalStatus.REQUESTED  # blue, waiting

    # Waiting means it cannot be completed, and so cannot be charged.
    done = doctor_client.patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )
    assert done.status_code == 409, done.content
    assert done.json()["error"]["code"] == "approval_pending"


def test_a_cash_patient_leaves_no_entry_behind(world, priced_type, doctor_client):
    """Asking for an approval the company does not carry must not create a half-made entry."""
    from apps.chart.models import ToothEntry

    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=world["patient"]),
        dentition="permanent",
        tooth="21",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    before = ToothEntry.objects.filter(patient_id=world["patient"], tooth="21").count()
    r = doctor_client.post(
        f"/api/v1/patients/{world['patient']}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "21",
            "procedure_type": priced_type.pk,
            "status": "planned",
            "ask_approval": True,
        },
        format="json",
    )
    assert r.status_code == 409, r.content
    assert ToothEntry.objects.filter(patient_id=world["patient"], tooth="21").count() == before
    assert entry.pk is not None


def test_the_prior_approval_ask_refuses_a_procedure_type_that_is_not_a_number(
    world, priced_type, reviewer
):
    """Audit, 9 Dec: `?procedure_type=abc` answered 500; it answers 400, and a number still asks."""
    _, patient_id = company_patient(world)

    junk = prior(world, patient_id, "abc")
    assert junk.status_code == 400, junk.content
    assert junk.json()["error"]["code"] == "bad_procedure_type_id"

    asked = prior(world, patient_id, priced_type.pk)
    assert asked.status_code == 200, asked.content
    assert asked.json() == {"found": False}
