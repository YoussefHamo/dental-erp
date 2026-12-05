"""Completing a procedure puts its charge on the patient's open invoice, by itself.

Youssef, 5 Dec: nobody should have to remember to bill a procedure. The doctor completes it, the
charge lands on the visit's draft, and the cashier issues at checkout. The doctor never issues.
"""

from __future__ import annotations

import pytest
from django.utils.timezone import localdate

from apps.billing.models import Invoice, InvoiceStatus
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.invoices import delete_draft
from apps.billing.tests import conftest as billing_world
from apps.billing.tests.helpers import open_shift
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry, set_entry_status
from apps.patients.models import Patient
from apps.reports.selectors import invoice_bridge

world = billing_world.world


@pytest.fixture
def patient_obj(world):
    return Patient.objects.get(pk=world["patient"])


@pytest.fixture
def type_for(world):
    def make(code: str, billing_code: str) -> ProcedureType:
        return ProcedureType.objects.create(
            code=code,
            name_ar=f"نوع {code}",
            color="#123456",
            billing_procedure_id=world["procs"][billing_code],
        )

    return make


def test_completing_a_procedure_opens_a_draft_holding_it(world, patient_obj, type_for):
    open_shift(world)
    kind = type_for("FILLING", "FILL")
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="11",
        procedure_type_id=kind.pk,
        status="completed",
    )
    invoice = Invoice.objects.filter(patient=patient_obj, status=InvoiceStatus.DRAFT).first()
    assert invoice is not None
    entry.refresh_from_db()
    assert entry.invoice_line_id is not None
    assert entry.invoice_line.invoice_id == invoice.pk
    assert invoice.total_pt == entry.patient_share_pt


def test_a_second_completion_on_the_same_visit_joins_the_same_draft(world, patient_obj, type_for):
    open_shift(world)
    kind = type_for("FILLING2", "FILL")
    first = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="12",
        procedure_type_id=kind.pk,
        status="planned",
    )
    set_entry_status(user=world["doctor"], entry=first, status="completed")
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="13",
        procedure_type_id=kind.pk,
        status="completed",
    )
    drafts = Invoice.objects.filter(patient=patient_obj, status=InvoiceStatus.DRAFT)
    assert drafts.count() == 1
    invoice = drafts.first()
    assert invoice.lines.count() == 2
    assert invoice.total_pt == 170_000  # two fillings at the specialist price


def test_discarding_the_draft_leaves_the_work_owing(world, patient_obj, type_for):
    """A cashier must not be able to hide work by throwing the draft away."""
    open_shift(world)
    kind = type_for("FILLING3", "FILL")
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="14",
        procedure_type_id=kind.pk,
        status="completed",
    )
    owner = world["users"]["owner"]
    day = localdate()
    balance_before = patient_balance_pt(owner, patient_obj.pk)
    unissued_before = invoice_bridge(owner, day, day)["completed_unissued_pt"]
    assert unissued_before > 0  # the draft is counted while it holds the work

    invoice = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    delete_draft(user=world["users"]["reception"], invoice_id=invoice.pk)
    entry.refresh_from_db()
    # The entry is free again, so the charge is still there to be billed: nothing issued carries it.
    assert entry.invoice_line_id is None
    assert entry.patient_share_pt > 0
    # Discarding moved the work from "in a draft" to "in no invoice", and the figure moved with it
    # rather than dropping to zero: money is still owed (Youssef, 5 Dec).
    bridge = invoice_bridge(owner, day, day)
    assert bridge["completed_unissued"] == 1
    assert bridge["completed_unissued_pt"] == unissued_before
    assert patient_balance_pt(owner, patient_obj.pk) == balance_before


def test_a_failure_while_billing_leaves_no_half_written_draft(
    world, patient_obj, type_for, monkeypatch
):
    """A swallowed error inside the transaction must not leave a draft behind.

    The billing step runs in its own savepoint, so a refusal or a failure rolls back to it and the
    completion stands with its money in the balance (reviewer, 5 Dec: a swallowed exception inside
    a transaction is how money goes missing quietly).
    """
    import apps.billing.services.completed as completed_service
    from apps.core.errors import DomainError

    open_shift(world)
    kind = type_for("FILLING9", "FILL")

    def boom(invoice):
        raise DomainError("billing failed halfway")

    monkeypatch.setattr(completed_service, "_recount", boom)
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="15",
        procedure_type_id=kind.pk,
        status="completed",
    )
    # The completion stands, and nothing of the billing attempt survives.
    assert entry.status == "completed"
    entry.refresh_from_db()
    assert entry.invoice_line_id is None
    assert not Invoice.objects.filter(patient=patient_obj, is_deleted=False).exists()


def test_the_same_tooth_completed_twice_refuses_a_second_charge(world, patient_obj, type_for):
    """A double submit in the chair is a second click, not a second filling (reviewer, 5 Dec)."""
    from apps.core.errors import InvariantViolation

    open_shift(world)
    kind = type_for("FILLING8", "FILL")
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="11",
        procedure_type_id=kind.pk,
        status="completed",
    )
    with pytest.raises(InvariantViolation) as exc:
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="11",
            procedure_type_id=kind.pk,
            status="completed",
        )
    assert exc.value.code == "entry_already_completed"
    draft = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT, is_deleted=False)
    assert draft.lines.filter(is_deleted=False).count() == 1


def test_an_unbilled_completion_is_swept_into_the_next_draft(world, patient_obj, type_for):
    """One visit, one draft, every unbilled completed procedure inside it (reviewer, 5 Dec)."""
    kind = type_for("FILLING7", "FILL")
    # Completed with no drawer open: nothing to put it on, so the money stays in the balance.
    orphan = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="12",
        procedure_type_id=kind.pk,
        status="completed",
    )
    assert orphan.invoice_line_id is None

    open_shift(world)
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="13",
        procedure_type_id=kind.pk,
        status="completed",
    )
    invoice = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT, is_deleted=False)
    assert invoice.lines.filter(is_deleted=False).count() == 2
    orphan.refresh_from_db()
    assert orphan.invoice_line_id is not None
    assert orphan.invoice_line.invoice_id == invoice.pk


def test_the_draft_belongs_to_the_newest_open_drawer(world, patient_obj, type_for):
    """The oldest open shift is often a stale morning drawer (reviewer, 5 Dec)."""
    open_shift(world, who="reception")
    newest = open_shift(world, who="reception2")
    kind = type_for("FILLING6", "FILL")
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="14",
        procedure_type_id=kind.pk,
        status="completed",
    )
    invoice = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT, is_deleted=False)
    assert invoice.shift_id == newest["id"]
