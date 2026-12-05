"""Completing a procedure puts its charge on the patient's open invoice, by itself.

Youssef, 5 Dec: nobody should have to remember to bill a procedure. The doctor completes it, the
charge lands on the visit's draft, and the cashier issues at checkout. The doctor never issues.
"""

from __future__ import annotations

import pytest

from apps.billing.models import Invoice, InvoiceStatus
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.common import today_cairo
from apps.billing.services.invoices import delete_draft
from apps.billing.tests import conftest as billing_world
from apps.billing.tests.helpers import open_shift
from apps.chart.models import ProcedureType, ToothEntry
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
    # The clinic's day, not the server's: they differ for the two hours after midnight in Cairo,
    # and a period asked for on the wrong day answers zero (found 6 Dec).
    day = today_cairo()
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


def _visit(world, patient_obj, day_offset: int = 0):
    from datetime import timedelta

    from django.utils.timezone import now

    from apps.appointments.models import Appointment

    start = now() + timedelta(days=day_offset)
    return Appointment.objects.create(
        patient=patient_obj,
        doctor=world["doctor"],
        branch=world["branch"],
        start=start,
        end=start + timedelta(minutes=30),
    )


def test_the_same_tooth_may_be_completed_again_in_a_later_visit(world, patient_obj, type_for):
    """A filling three months ago must not block a real one today (Youssef, 5 Dec)."""
    from apps.billing.services.invoices import issue

    open_shift(world)
    kind = type_for("FILLINGV", "FILL")
    first_visit = _visit(world, patient_obj, day_offset=-30)
    second_visit = _visit(world, patient_obj, day_offset=0)

    first = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
        appointment_id=first_visit.pk,
    )
    # The fixture stands in for a completion made that day: the row was written 30 days ago, not
    # this morning, and the guard reads when the work was written as well as the day it carries.
    from datetime import datetime, time

    from apps.appointments.services.schedule import CAIRO

    old_day = first_visit.start.astimezone(CAIRO).date()
    ToothEntry.objects.filter(pk=first.pk).update(
        completed_on=old_day,
        completed_at=datetime.combine(old_day, time(11, 0), tzinfo=CAIRO),
    )
    first_draft = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT)
    issue(user=world["users"]["reception"], invoice_id=first_draft.pk)

    second = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
        appointment_id=second_visit.pk,
    )
    assert first.pk != second.pk
    # Each visit keeps its own draft, and the later one carries only today's work.
    second_draft = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT)
    assert second_draft.pk != first_draft.pk
    assert second_draft.lines.filter(is_deleted=False).count() == 1
    second.refresh_from_db()
    assert second.invoice_line.invoice_id == second_draft.pk


def test_the_same_tooth_twice_in_one_visit_is_refused(world, patient_obj, type_for):
    from apps.core.errors import InvariantViolation

    open_shift(world)
    kind = type_for("FILLINGW", "FILL")
    visit = _visit(world, patient_obj)
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
        appointment_id=visit.pk,
    )
    with pytest.raises(InvariantViolation) as exc:
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="16",
            procedure_type_id=kind.pk,
            status="completed",
            appointment_id=visit.pk,
        )
    assert exc.value.code == "entry_already_completed"


def test_a_screen_with_no_appointment_still_refuses_a_double_click(
    world, patient_obj, type_for, monkeypatch
):
    """The day stands in for the visit, so the fallback is a guard and not a hole."""
    from apps.core.errors import InvariantViolation

    open_shift(world)
    kind = type_for("FILLINGX", "FILL")
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
    )
    with pytest.raises(InvariantViolation) as exc:
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="16",
            procedure_type_id=kind.pk,
            status="completed",
        )
    assert exc.value.code == "entry_already_completed"

    # The same tooth on a later day, with no appointment on either: allowed again.
    from datetime import timedelta

    import apps.chart.services as chart_services

    monkeypatch.setattr(chart_services, "today_cairo", lambda: today_cairo() + timedelta(days=1))
    later = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="completed",
    )
    assert later.pk is not None


def test_taking_a_completion_back_does_not_crash_the_next_line(world, patient_obj, type_for):
    """A released line keeps its position, so the next line must not reuse it (Main, 5 Dec).

    Complete A, take A back to planned, complete B on the same tooth: the second insert asked for
    the position the released line still holds and the clinic saw a 500 on uniq_line_position.
    """
    from apps.billing.models import InvoiceLine

    open_shift(world)
    kind = type_for("FILLPOS", "FILL")
    first = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="11",
        procedure_type_id=kind.pk,
        status="planned",
    )
    second = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="11",
        procedure_type_id=kind.pk,
        status="planned",
    )
    set_entry_status(user=world["doctor"], entry=first, status="completed")
    set_entry_status(user=world["doctor"], entry=first, status="planned")
    set_entry_status(user=world["doctor"], entry=second, status="completed")

    draft = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.DRAFT)
    live = InvoiceLine.objects.filter(invoice=draft)
    positions = sorted(ln.position for ln in live)
    assert len(positions) == len(set(positions))
    assert second.refresh_from_db() is None  # the second completion stands, with its line


def test_voiding_an_old_invoice_does_not_block_todays_filling(world, patient_obj, type_for):
    """The guard reads when the work was completed, not when the row was last touched (Main, 5 Dec).

    Voiding an old invoice rewrites updated_at to today, so a guard reading it would refuse a new
    filling on that tooth until tomorrow.
    """
    from datetime import datetime, time, timedelta

    from apps.appointments.services.schedule import CAIRO

    open_shift(world)
    kind = type_for("FILLVOID", "FILL")
    old = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="21",
        procedure_type_id=kind.pk,
        status="completed",
    )
    old_day = datetime.now(CAIRO).date() - timedelta(days=60)
    ToothEntry.objects.filter(pk=old.pk).update(
        completed_on=old_day,
        completed_at=datetime.combine(old_day, time(11, 0), tzinfo=CAIRO),
        # The row is touched today by something else entirely, which is the trap.
        updated_at=datetime.now(CAIRO),
    )

    today = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="21",
        procedure_type_id=kind.pk,
        status="completed",
    )
    assert today.pk != old.pk


def test_completing_again_after_an_undo_stamps_today(world, patient_obj, type_for):
    """A completion taken back and made again is today's work, and the guard must see it.

    A stamp left over from the first completion would sit outside the guard's day, and the tooth
    could then be charged twice (reviewer, 5 Dec). An undo on its own still changes neither
    column."""
    from datetime import datetime, time, timedelta

    from apps.appointments.services.schedule import CAIRO
    from apps.core.errors import InvariantViolation

    open_shift(world)
    kind = type_for("FILLBACK", "FILL")
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="22",
        procedure_type_id=kind.pk,
        status="completed",
    )
    old_day = datetime.now(CAIRO).date() - timedelta(days=2)
    ToothEntry.objects.filter(pk=entry.pk).update(
        completed_on=old_day,
        completed_at=datetime.combine(old_day, time(11, 0), tzinfo=CAIRO),
    )
    entry.refresh_from_db()

    set_entry_status(user=world["doctor"], entry=entry, status="planned")
    entry.refresh_from_db()
    # Taking it back leaves the record of when the work was done alone.
    assert entry.completed_on == old_day
    assert entry.completed_at.astimezone(CAIRO).date() == old_day

    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    today = datetime.now(CAIRO).date()
    assert entry.completed_on == today
    assert entry.completed_at.astimezone(CAIRO).date() == today

    # And the guard reads it: the same tooth cannot be charged again today.
    with pytest.raises(InvariantViolation):
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="22",
            procedure_type_id=kind.pk,
            status="completed",
        )


def test_the_migration_dates_an_old_completion_to_its_own_day(world, patient_obj, type_for):
    """The back-fill reads the day the work happened, not the day the row was last touched.

    A completion touched today for any other reason would otherwise come out stamped today and
    block that tooth (reviewer, 5 Dec)."""
    import importlib
    from datetime import datetime, time, timedelta

    from django.apps import apps as django_apps

    from apps.appointments.services.schedule import CAIRO

    open_shift(world)
    kind = type_for("FILLMIG", "FILL")
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="23",
        procedure_type_id=kind.pk,
        status="completed",
    )
    worked = datetime.now(CAIRO).date() - timedelta(days=3)
    ToothEntry.objects.filter(pk=entry.pk).update(
        completed_at=None,
        completed_on=worked,
        created_at=datetime.combine(worked, time(9, 0), tzinfo=CAIRO),
        updated_at=datetime.now(CAIRO),  # the trap: the row is touched today
    )
    migration = importlib.import_module("apps.chart.migrations.0012_completed_at")
    migration.stamp_existing_completions(django_apps, None)
    entry.refresh_from_db()
    assert entry.completed_at.astimezone(CAIRO).date() == worked

    # With no day on the row, the moment it was created is the next best record.
    ToothEntry.objects.filter(pk=entry.pk).update(
        completed_at=None,
        completed_on=None,
        created_at=datetime.combine(worked, time(9, 0), tzinfo=CAIRO),
    )
    migration.stamp_existing_completions(django_apps, None)
    entry.refresh_from_db()
    assert entry.completed_at.astimezone(CAIRO).date() == worked
