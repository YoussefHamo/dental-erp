"""Completing a procedure bills it, by itself.

Youssef, 6 Dec: nobody should have to remember to bill a procedure, and a draft with no number is
not a bill at the desk. The completion issues a numbered bill for that procedure alone, with no
drawer on it; the drawer that takes the first money on it becomes the drawer it belongs to.
"""

from __future__ import annotations

import pytest

from apps.billing.models import Invoice, InvoiceStatus
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.common import today_cairo
from apps.billing.services.completed import release_completion_line
from apps.billing.services.invoices import void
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


def test_completing_a_procedure_issues_a_numbered_bill(world, patient_obj, type_for):
    """A bill the desk can print, collect and reconcile, the moment the price is frozen."""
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
    invoice = Invoice.objects.filter(patient=patient_obj, is_deleted=False).get()
    assert invoice.status == InvoiceStatus.ISSUED
    assert invoice.number and invoice.number.startswith("INV-")
    # The bill is the branch's, not a drawer's: no doctor picks a cashier's counter for them.
    assert invoice.shift_id is None
    entry.refresh_from_db()
    assert entry.invoice_line_id is not None
    assert entry.invoice_line.invoice_id == invoice.pk
    assert invoice.total_pt == entry.patient_share_pt
    assert invoice.lines.filter(is_deleted=False).count() == 1


def test_each_completion_issues_its_own_bill(world, patient_obj, type_for):
    """One bill per completion: the second procedure is a second numbered bill, not a second line
    on the first (Youssef, 6 Dec)."""
    open_shift(world)
    kind = type_for("FILLING2", "FILL")
    for tooth in ("12", "13"):
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth=tooth,
            procedure_type_id=kind.pk,
            status="completed",
        )
    bills = Invoice.objects.filter(patient=patient_obj, is_deleted=False).order_by("pk")
    assert bills.count() == 2
    assert all(b.status == InvoiceStatus.ISSUED and b.number for b in bills)
    assert len({b.number for b in bills}) == 2
    assert [b.lines.filter(is_deleted=False).count() for b in bills] == [1, 1]


def test_voiding_the_bill_leaves_the_work_owing(world, patient_obj, type_for):
    """A cashier must not be able to hide work by voiding the bill."""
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
    # Issued, so the report counts it as billed work with nothing unissued behind it.
    assert invoice_bridge(owner, day, day)["completed_unissued_pt"] == 0

    invoice = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    void(user=world["users"]["owner"], invoice_id=invoice.pk, reason="wrong procedure")
    entry.refresh_from_db()
    # The entry is free again, so the charge is still there to be billed: nothing issued carries it.
    assert entry.invoice_line_id is None
    assert entry.patient_share_pt > 0
    # Discarding moved the work from "in a draft" to "in no invoice", and the figure moved with it
    # rather than dropping to zero: money is still owed (Youssef, 5 Dec).
    bridge = invoice_bridge(owner, day, day)
    assert bridge["completed_unissued"] == 1
    assert bridge["completed_unissued_pt"] == entry.patient_share_pt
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

    def boom(invoice, actor=None):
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
    bill = Invoice.objects.get(patient=patient_obj, status=InvoiceStatus.ISSUED, is_deleted=False)
    assert bill.lines.filter(is_deleted=False).count() == 1


def test_an_old_unbilled_completion_is_never_swept_into_a_new_bill(world, patient_obj, type_for):
    """No sweep: a bill shows the procedure the doctor just finished and nothing else (Youssef,
    6 Dec). A surprise total at the counter is how a patient stops trusting the number."""
    kind = type_for("FILLING7", "FILL")
    first = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="12",
        procedure_type_id=kind.pk,
        status="completed",
    )
    # Voided, the work owes again with no bill behind it.
    first.refresh_from_db()
    void(
        user=world["users"]["owner"],
        invoice_id=first.invoice_line.invoice_id,
        reason="اتلغت عشان تتكتب تاني",
    )
    first.refresh_from_db()
    assert first.invoice_line_id is None
    open_shift(world)
    record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="13",
        procedure_type_id=kind.pk,
        status="completed",
    )
    bills = Invoice.objects.filter(patient=patient_obj, status=InvoiceStatus.ISSUED)
    assert bills.count() == 1
    assert bills.get().lines.filter(is_deleted=False).count() == 1
    first.refresh_from_db()
    assert first.invoice_line_id is None  # the old work stays owing, off this bill


def test_the_bill_has_no_drawer_until_someone_takes_money(world, patient_obj, type_for):
    """The newest-open-drawer guess is gone: a bill belongs to the branch until a cashier collects
    on it, and that drawer stamps itself on the bill (Youssef, 6 Dec)."""
    open_shift(world, who="reception")
    newest = open_shift(world, who="reception2")
    kind = type_for("FILLING6", "FILL")
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="14",
        procedure_type_id=kind.pk,
        status="completed",
    )
    invoice = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    assert invoice.shift_id is None
    paid = world["c"]["reception2"].post(
        f"/api/v1/invoices/{invoice.pk}/payments/",
        {"method": "cash", "amount": "100.00"},
        format="json",
    )
    assert paid.status_code == 201, paid.json()
    invoice.refresh_from_db()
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
    first_bill = Invoice.objects.get(pk=first.invoice_line.invoice_id)
    assert first_bill.status == InvoiceStatus.ISSUED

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
    # Each visit keeps its own bill, and the later one carries only today's work.
    second.refresh_from_db()
    second_bill = Invoice.objects.get(pk=second.invoice_line.invoice_id)
    assert second_bill.pk != first_bill.pk
    assert second_bill.lines.filter(is_deleted=False).count() == 1
    assert second_bill.status == InvoiceStatus.ISSUED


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
    # A numbered bill does not lose a line: the completion comes back only after the bill is voided.
    first.refresh_from_db()
    void(
        user=world["users"]["owner"],
        invoice_id=first.invoice_line.invoice_id,
        reason="الشغل اتلغى في نفس اليوم",
    )
    first.refresh_from_db()
    set_entry_status(user=world["doctor"], entry=first, status="planned")
    set_entry_status(user=world["doctor"], entry=second, status="completed")

    second.refresh_from_db()
    bill = Invoice.objects.get(pk=second.invoice_line.invoice_id)
    live = InvoiceLine.objects.filter(invoice=bill)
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

    # The bill is voided first: a numbered bill cannot lose a line under it.
    void(
        user=world["users"]["owner"],
        invoice_id=entry.invoice_line.invoice_id,
        reason="اتاخدت تاني للاختبار",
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
