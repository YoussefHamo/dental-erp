"""MONEY-RULES 27-30: the invoice is made from completed procedures, each billed once."""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import Invoice, InvoiceStatus, Procedure, ProcedurePrice
from apps.billing.services.completed import create_draft_from_entries
from apps.billing.services.invoices import issue, void
from apps.billing.services.shifts import open_shift
from apps.billing.tests.helpers import code_of
from apps.chart.models import ProcedureType, ToothEntry
from apps.chart.services import record_entry, set_entry_status
from apps.core.errors import InvariantViolation
from apps.patients.models import Patient


@pytest.fixture
def type_with_fill(world, db):
    """The chart's composite1 type linked to FILL and priced at 3000.00 on the cash list."""
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    price = ProcedurePrice.objects.create(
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
    return kind, price


def a_shift(world):
    return open_shift(
        user=world["users"]["reception"], branch_id=world["branch"].pk, opening_float_pt=0
    )


def completed_entry(world, kind) -> ToothEntry:
    patient = Patient.objects.get(pk=world["patient"])
    return record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
    )


def the_draft(patient) -> Invoice:
    """The draft the completion itself opened: the cashier issues this one, not a new one."""
    return Invoice.objects.get(patient=patient, status=InvoiceStatus.DRAFT, is_deleted=False)


def test_an_invoice_is_made_from_a_completed_procedure(world, type_with_fill):
    """The invoice exists without the cashier: completing the procedure made it (Youssef, 5 Dec)."""
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    inv = the_draft(patient)
    line = inv.lines.get()
    assert (line.unit_price_pt, line.total_pt, inv.total_pt) == (300_000, 300_000, 300_000)
    entry.refresh_from_db()
    assert entry.invoice_line_id == line.pk


def test_the_same_procedure_is_never_billed_twice(world, type_with_fill):
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    inv = the_draft(patient)
    with pytest.raises(InvariantViolation) as exc:
        create_draft_from_entries(
            user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
        )
    assert exc.value.code == "entry_already_invoiced"
    # The refusal is not a message: the procedure is on one line, on one draft, and stays there.
    assert inv.lines.filter(is_deleted=False).count() == 1
    assert (
        Invoice.objects.filter(
            patient=patient, status=InvoiceStatus.DRAFT, is_deleted=False
        ).count()
        == 1
    )


def test_a_planned_procedure_is_not_billed(world, type_with_fill):
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
    )
    with pytest.raises(InvariantViolation) as exc:
        create_draft_from_entries(
            user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
        )
    assert exc.value.code == "entry_not_completed"


def test_a_voided_invoice_frees_the_procedure(world, type_with_fill):
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    inv = the_draft(patient)
    issue(user=world["users"]["reception"], invoice_id=inv.pk)
    void(user=world["users"]["owner"], invoice_id=inv.pk, reason="wrong procedure")
    entry.refresh_from_db()
    assert entry.invoice_line_id is None
    assert Invoice.objects.get(pk=inv.pk).status == "void"
    # Voided, the procedure owes again and can be billed on a fresh draft.
    again = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    assert again.lines.get().total_pt == 300_000


def test_reception_bills_completed_procedures_through_the_api(world, type_with_fill):
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    c = world["c"]["reception"]
    # Nothing is left for the cashier to bill: the completion already put it on the draft.
    assert c.get(f"/api/v1/patients/{patient.pk}/billable/").json() == []
    made = c.post(
        "/api/v1/invoices/from-completed/",
        {"patient": patient.pk, "entries": [entry.pk]},
        format="json",
    )
    assert made.status_code == 409 and code_of(made) == "entry_already_invoiced"
    # The refusal names the invoice that already carries it, so the screen can link to it.
    draft_id = made.json()["error"]["details"]["invoice"]
    assert Invoice.objects.get(pk=draft_id).status == InvoiceStatus.DRAFT
    drafts = c.get(f"/api/v1/invoices/?patient={patient.pk}&status=draft").json()
    assert len(drafts) == 1 and drafts[0]["total"] == "3000.00"


def test_a_deposit_is_taken_through_the_api(world, type_with_fill):
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    c = world["c"]["reception"]
    made = c.post(
        "/api/v1/advances/",
        {"patient": patient.pk, "method": "cash", "amount": "500.00"},
        format="json",
    )
    assert made.status_code == 201, made.content
    assert made.json()["left"] == "500.00" and made.json()["invoices"] == []
    listed = c.get(f"/api/v1/advances/?patient={patient.pk}").json()
    assert len(listed) == 1


def test_the_line_carries_the_completing_doctor_not_the_recorder(world, type_with_fill):
    """A consultant records the procedure, the specialist completes it: the line names them."""
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = record_entry(
        user=world["consultant"],
        patient=patient,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="planned",
    )
    assert entry.doctor_id == world["consultant"].pk
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    inv = the_draft(patient)
    line = inv.lines.get()
    assert line.doctor_id == world["doctor"].pk
    assert inv.doctor_id == world["doctor"].pk
