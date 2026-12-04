"""MONEY-RULES 27-32: deposits, and the balance the chart decides."""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import Advance, AdvanceUse, Procedure, ProcedurePrice
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.advances import take_advance
from apps.billing.services.common import advance_remaining_pt, paid_toward
from apps.billing.services.completed import billable_entries, create_draft_from_entries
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
    assert advance_remaining_pt(advance) == 100_000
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
    assert advance_remaining_pt(advance) == 0
    assert AdvanceUse.objects.get(advance=advance).invoice_id == inv.pk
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
    assert advance_remaining_pt(Advance.objects.get(patient=patient)) == 200_000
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
    assert advance_remaining_pt(advance) == 100_000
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


def test_a_deposit_split_over_two_invoices_leaves_the_rest_on_the_patient(world, type_with_fill):
    """Reviewer case: 5000 deposit, a 3000 invoice, then a second 3000 invoice takes 2000."""
    patient = setup_world(world)
    take_advance(
        user=world["users"]["reception"], patient=patient, method="cash", amount_pt=500_000
    )
    first = a_completed_entry(world, type_with_fill)
    invoice_one = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[first.pk]
    )
    issue(user=world["users"]["reception"], invoice_id=invoice_one.pk)
    second = record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="26",
        procedure_type_id=type_with_fill.pk,
        status="completed",
    )
    invoice_two = create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[second.pk]
    )
    issue(user=world["users"]["reception"], invoice_id=invoice_two.pk)
    advance = Advance.objects.get(patient=patient)
    # 5000 - 3000 on the first invoice leaves 2000, and the second invoice takes all of it.
    assert advance_remaining_pt(advance) == 0
    uses = {u.invoice_id: u.amount_pt for u in AdvanceUse.objects.filter(advance=advance)}
    assert uses == {invoice_one.pk: 300_000, invoice_two.pk: 200_000}
    # The invoice and the balance agree: 3000 on the second invoice, 2000 of it from the deposit.
    assert paid_toward(invoice_two.pk) == 200_000
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 100_000


def test_a_draft_does_not_hide_the_debt(world, type_with_fill):
    """Reviewer case: 3000 completed, a draft is made, the balance stays 3000."""
    patient = setup_world(world)
    entry = a_completed_entry(world, type_with_fill)
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 300_000
    create_draft_from_entries(
        user=world["users"]["reception"], patient=patient, entry_ids=[entry.pk]
    )
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 300_000


def test_completed_outside_is_recorded_but_never_billed(world, type_with_fill):
    """Rule 27: only Completed carries money."""
    patient = setup_world(world)
    entry = record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="16",
        procedure_type_id=type_with_fill.pk,
        status="completed_outside",
    )
    entry.refresh_from_db()
    assert entry.gross_pt is None and entry.patient_share_pt == 0
    assert billable_entries(patient) == []
    assert patient_balance_pt(world["users"]["reception"], patient.pk) == 0
