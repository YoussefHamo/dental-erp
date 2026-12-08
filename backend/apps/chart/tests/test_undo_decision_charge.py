"""A late decision's charge comes off the patient's bill when the procedure is undone.

The work came off the chart, so nothing for it may be left owing: the charge the decision put on
the patient's own bill is reversed with the procedure, the same way the chart's undo reverses the
procedure's own line, and the drawer rule is the same one (قرار تنفيذي، 8 Dec).
"""

# ruff: noqa: F811  (fixtures reused from the approvals and claims tests)

from __future__ import annotations

import pytest

from apps.billing.models import Invoice, InvoiceLine, PatientCredit
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.completed import (
    backfill_decision_charge_pointers,
    decision_charges,
)
from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.billing.tests.helpers import open_shift, pay
from apps.core.models import AuditLog
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    priced_type,
    reviewer,
    world,
)
from apps.insurance.tests.test_claims import (  # noqa: F401  (reused helpers)
    company_patient,
    completed_entry,
    decide,
    late_ask,
)

pytestmark = pytest.mark.django_db


def a_billed_procedure_with_a_late_drop(world, reviewer, priced_type):
    """Completed at 60% cover, billed, then a late decision pushes more onto the patient."""
    company, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    answered = decide(
        reviewer, late_ask(world, entry), status="partial", approved_percent="40.00", reason="تعديل"
    )
    assert answered.status_code == 200, answered.json()
    entry.refresh_from_db()
    charges = decision_charges(entry)
    assert len(charges) == 1
    return entry, patient_id, charges[0]


def undo(world, entry, who="owner", reason="السن الغلط"):
    return world["c"][who].post(
        f"/api/v1/chart/entries/{entry.pk}/undo/", {"reason": reason}, format="json"
    )


def test_undoing_the_procedure_takes_back_the_charge_the_decision_added(
    world, reviewer, priced_type
):
    entry, patient_id, charge = a_billed_procedure_with_a_late_drop(world, reviewer, priced_type)
    owner = world["users"]["owner"]
    assert charge.total_pt == 50_000
    assert patient_balance_pt(owner, patient_id) == 150_000  # 100_000 billed + 50_000 charge

    r = undo(world, entry)
    assert r.status_code == 201, r.json()
    # The procedure came off the chart, so nothing for it is owed: not the billed share, not the
    # charge the late decision added.
    assert patient_balance_pt(owner, patient_id) == 0
    assert decision_charges(entry) == []
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1
    assert Invoice.objects.get(pk=charge.invoice_id).total_pt == 0
    assert AuditLog.objects.filter(
        action="invoice.charge_reversed", object_id=charge.invoice_id
    ).exists()


def test_a_paid_charge_is_not_reversed_without_a_drawer(world, reviewer, priced_type):
    entry, patient_id, charge = a_billed_procedure_with_a_late_drop(world, reviewer, priced_type)
    owner = world["users"]["owner"]
    shift = open_shift(world)
    bill = Invoice.objects.get(pk=charge.invoice_id)
    cash = f"{bill.total_pt // 100}.{bill.total_pt % 100:02d}"
    assert pay(world, bill.pk, bill.total_pt).status_code == 201
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{shift['id']}/close/", {"counted_cash": cash}, format="json"
    )
    assert closed.status_code == 200, closed.json()

    refused = undo(world, entry)
    assert refused.status_code == 409, refused.json()
    assert refused.json()["error"]["code"] == "no_open_shift"
    # Nothing was written: the charge still stands and the procedure is still completed.
    assert decision_charges(entry) == [charge]
    assert not InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).exists()

    drawer = open_shift(world)
    done = undo(world, entry)
    assert done.status_code == 201, done.json()
    assert decision_charges(entry) == []
    # He paid the 50_000 charge in cash and the charge is gone, so the clinic owes it back to him.
    assert patient_balance_pt(owner, patient_id) == -charge.total_pt
    credit = PatientCredit.objects.get(invoice_id=bill.pk)
    assert credit.amount_pt == charge.total_pt
    assert credit.shift_id == drawer["id"]


def test_the_backfill_points_a_charge_written_before_the_pointer(world, reviewer, priced_type):
    """The migration's job: find the charge from the record it left, and count what it cannot."""
    from apps.insurance.models import EntryAdjustment

    entry, patient_id, charge = a_billed_procedure_with_a_late_drop(world, reviewer, priced_type)
    adjustment = EntryAdjustment.objects.get(entry=entry, charge_invoice_line=charge)
    adjustment.charge_invoice_line = None
    adjustment.save(update_fields=["charge_invoice_line", "updated_at"])
    assert decision_charges(entry) == []

    assert backfill_decision_charge_pointers() == (1, 1, 0)
    adjustment.refresh_from_db()
    assert adjustment.charge_invoice_line_id == charge.pk
    assert decision_charges(entry) == [charge]

    # Two rows that could both be the one the charge came from: it is counted, not guessed.
    adjustment.charge_invoice_line = None
    adjustment.save(update_fields=["charge_invoice_line", "updated_at"])
    EntryAdjustment.objects.create(
        entry=entry,
        patient_share_delta_pt=charge.total_pt,
        company_share_delta_pt=-charge.total_pt,
        reason="صف تاني بنفس المبلغ",
    )
    assert backfill_decision_charge_pointers() == (1, 0, 1)
    adjustment.refresh_from_db()
    assert adjustment.charge_invoice_line_id is None
