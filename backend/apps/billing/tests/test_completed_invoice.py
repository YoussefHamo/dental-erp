"""MONEY-RULES 27-30: the invoice is made from completed procedures, each billed once."""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import (
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    Procedure,
    ProcedurePrice,
)
from apps.billing.services.completed import create_draft_from_entries
from apps.billing.services.invoices import void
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


def the_bill(patient) -> Invoice:
    """The bill the completion itself wrote: issued and numbered, with no drawer on it.

    A completion with no draft open for the patient issues its own bill for that procedure alone
    (Youssef, 6 Dec), and the bill sits on the branch until someone takes money on it. The one case
    where a completion joins a draft and stays a draft is a bill the desk is already building by
    hand - `test_a_completion_joins_a_draft_the_desk_is_building` below."""
    return Invoice.objects.get(patient=patient, status=InvoiceStatus.ISSUED, is_deleted=False)


def test_an_invoice_is_made_from_a_completed_procedure(world, type_with_fill):
    """The invoice exists without the cashier: completing the procedure made it (Youssef, 5 Dec).

    And it is a bill, not a draft: issued, numbered, and carrying no drawer, so a doctor finishing a
    procedure neither picks a cashier's drawer nor leaves the desk something to issue."""
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    inv = the_bill(patient)
    line = inv.lines.get()
    assert (line.unit_price_pt, line.total_pt, inv.total_pt) == (300_000, 300_000, 300_000)
    assert inv.number and inv.issued_at is not None
    assert inv.shift_id is None, "the completion chose no drawer"
    entry.refresh_from_db()
    assert entry.invoice_line_id == line.pk


def test_the_same_procedure_is_never_billed_twice(world, type_with_fill):
    """The double-bill guard, read off the rows rather than off the message.

    One completion, one charge: one line carries the procedure, one invoice carries it, and the
    second attempt at billing it is refused naming that invoice."""
    kind, _ = type_with_fill
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    entry = completed_entry(world, kind)
    inv = the_bill(patient)
    with pytest.raises(InvariantViolation) as exc:
        create_draft_from_entries(
            user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
        )
    assert exc.value.code == "entry_already_invoiced"
    assert exc.value.details["invoice"] == inv.pk
    # The refusal is not a message: the procedure is on one line, on one bill, and stays there.
    entry.refresh_from_db()
    assert entry.invoice_line_id is not None
    assert InvoiceLine.objects.filter(pk=entry.invoice_line_id, is_deleted=False).count() == 1
    assert ToothEntry.objects.filter(invoice_line__invoice__patient=patient).count() == 1
    assert inv.lines.filter(is_deleted=False).count() == 1
    # Nothing else was opened for this patient by the second attempt: one bill, not a bill and a
    # draft, which is the shape a double charge hides in.
    assert Invoice.objects.filter(patient=patient, is_deleted=False).count() == 1
    assert inv.total_pt == 300_000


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
    inv = the_bill(patient)  # the completion already issued it, so there is nothing to issue here
    void(user=world["users"]["owner"], invoice_id=inv.pk, reason="wrong procedure")
    entry.refresh_from_db()
    assert entry.invoice_line_id is None
    assert Invoice.objects.get(pk=inv.pk).status == "void"
    assert ToothEntry.objects.filter(invoice_line__invoice=inv).count() == 0
    # Voided, the procedure owes again and can be billed on a fresh invoice.
    again = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    assert again.pk != inv.pk
    assert again.lines.get().total_pt == 300_000
    entry.refresh_from_db()
    assert entry.invoice_line.invoice_id == again.pk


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
    # The refusal names the invoice that already carries it, so the screen can link to it. That
    # invoice is the completion's own bill, issued - not a draft waiting for someone to issue it.
    bill_id = made.json()["error"]["details"]["invoice"]
    assert Invoice.objects.get(pk=bill_id).status == InvoiceStatus.ISSUED
    bills = c.get(f"/api/v1/invoices/?patient={patient.pk}&status=issued").json()
    assert len(bills) == 1 and bills[0]["total"] == "3000.00"
    assert c.get(f"/api/v1/invoices/?patient={patient.pk}&status=draft").json() == []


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
    inv = the_bill(patient)
    line = inv.lines.get()
    assert line.doctor_id == world["doctor"].pk
    assert inv.doctor_id == world["doctor"].pk


def test_the_advance_list_refuses_a_patient_filter_that_is_not_a_number(world, type_with_fill):
    """A word where an id belongs answers 400 with a code, not a 500 out of the database.

    Audit, 9 Dec: `/api/v1/advances/?patient=abc` reached the ORM as a string and the request died
    with a trace id. The same link with a number beside it answered normally, and still does.
    """
    patient = Patient.objects.get(pk=world["patient"])
    a_shift(world)
    c = world["c"]["reception"]
    made = c.post(
        "/api/v1/advances/",
        {"patient": patient.pk, "method": "cash", "amount": "500.00"},
        format="json",
    )
    assert made.status_code == 201, made.content

    junk = c.get("/api/v1/advances/?patient=abc")
    assert junk.status_code == 400, junk.content
    assert junk.json()["error"]["code"] == "bad_patient_id"

    listed = c.get(f"/api/v1/advances/?patient={patient.pk}")
    assert listed.status_code == 200, listed.content
    assert len(listed.json()) == 1
