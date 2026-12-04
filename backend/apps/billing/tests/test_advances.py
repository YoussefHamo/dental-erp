"""MONEY-RULES 27-32: deposits, and the balance the chart decides."""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import Advance, Procedure, ProcedurePrice
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.advances import take_advance
from apps.billing.services.completed import create_draft_from_entries
from apps.billing.services.invoices import issue, void
from apps.billing.services.shifts import open_shift
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.patients.models import Patient


@pytest.fixture
def type_with_fill(world, db):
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


def setup_world(world):
    patient = Patient.objects.get(pk=world["patient"])
    open_shift(user=world["users"]["reception"], branch_id=world["branch"].pk, opening_float_pt=0)
    return patient


def a_completed_entry(world, kind):
    return record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=world["patient"]),
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
    )


def test_a_deposit_is_taken_before_any_invoice(world, type_with_fill):
    patient = setup_world(world)
    advance = take_advance(
        user=world["users"]["reception"], patient=patient, method="cash", amount_pt=100_000
    )
    assert advance.invoice_id is None and advance.applied_pt == 0
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == -100_000


def test_the_first_invoice_takes_the_deposit(world, type_with_fill):
    patient = setup_world(world)
    take_advance(
        user=world["users"]["reception"], patient=patient, method="cash", amount_pt=100_000
    )
    entry = a_completed_entry(world, type_with_fill)
    inv = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    issue(user=world["users"]["reception"], invoice_id=inv.pk)
    advance = Advance.objects.get(patient=patient)
    assert advance.invoice_id == inv.pk and advance.applied_pt == 100_000
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 200_000


def test_a_deposit_larger_than_the_invoice_keeps_the_rest(world, type_with_fill):
    patient = setup_world(world)
    take_advance(
        user=world["users"]["reception"], patient=patient, method="cash", amount_pt=500_000
    )
    entry = a_completed_entry(world, type_with_fill)
    inv = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    issue(user=world["users"]["reception"], invoice_id=inv.pk)
    assert Advance.objects.get(patient=patient).applied_pt == 300_000
    # The invoice is settled; the leftover deposit still sits on the patient as a credit.
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == -200_000


def test_a_voided_invoice_hands_the_deposit_back(world, type_with_fill):
    patient = setup_world(world)
    take_advance(
        user=world["users"]["reception"], patient=patient, method="cash", amount_pt=100_000
    )
    entry = a_completed_entry(world, type_with_fill)
    inv = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    issue(user=world["users"]["reception"], invoice_id=inv.pk)
    void(user=world["users"]["owner"], invoice_id=inv.pk, reason="wrong tooth")
    advance = Advance.objects.get(patient=patient)
    assert advance.invoice_id is None and advance.applied_pt == 0
    # The procedure owes again, and the deposit is still the patient's money.
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 200_000


def test_a_deposit_needs_a_reference_when_it_is_not_cash(world, type_with_fill):
    patient = setup_world(world)
    with pytest.raises(ValidationFailed):
        take_advance(
            user=world["users"]["reception"],
            patient=patient,
            method="instapay",
            amount_pt=100_000,
        )


def test_a_deposit_needs_an_open_shift(world, type_with_fill):
    patient = Patient.objects.get(pk=world["patient"])
    with pytest.raises(InvariantViolation) as exc:
        take_advance(
            user=world["users"]["reception"], patient=patient, method="cash", amount_pt=100_000
        )
    assert exc.value.code == "no_open_shift"
