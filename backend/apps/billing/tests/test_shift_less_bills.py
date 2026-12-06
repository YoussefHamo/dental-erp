"""A bill a completion issued belongs to the branch until a cashier takes money on it (Youssef,
6 Dec). No drawer picks it for them: the drawer that collects stamps itself on it, and any other
cashier who collects keeps the money in their own drawer (MONEY-RULES 13)."""

from __future__ import annotations

import pytest

from apps.billing.models import Invoice, InvoiceStatus, Payment, Shift
from apps.billing.services.shifts import shift_totals
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.billing.tests.helpers import pay
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry
from apps.patients.models import Patient

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(billing_world):  # noqa: F811
    return billing_world


def _completion_bill(world, tooth="11", code="FILL") -> Invoice:
    kind = ProcedureType.objects.create(
        code=f"K{tooth}",
        name_ar="نوع",
        color="#123456",
        billing_procedure_id=world["procs"][code],
    )
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=world["patient"]),
        dentition="permanent",
        tooth=tooth,
        procedure_type_id=kind.pk,
        status="completed",
    )
    entry.refresh_from_db()
    return Invoice.objects.get(pk=entry.invoice_line.invoice_id)


def _open(world, who):
    r = world["c"][who].post(
        "/api/v1/shifts/", {"branch": world["branch"].pk, "opening_float": "0.00"}, format="json"
    )
    assert r.status_code == 201, r.json()
    return r.json()


def test_a_drawer_less_bill_shows_in_the_unpaid_list_of_a_cashier_in_the_branch(world):
    """The whole point of unpinning it: the person who has to collect can find it."""
    _open(world, "reception2")
    bill = _completion_bill(world)
    assert bill.shift_id is None
    rows = world["c"]["reception2"].get("/api/v1/invoices/?unpaid=1").json()
    assert [row["id"] for row in rows] == [bill.pk]
    assert rows[0]["counter"] is None


def test_the_first_payment_stamps_the_drawer_and_a_second_drawer_keeps_its_own(world):
    """The stamp names the drawer the bill belongs to; the money lands in whoever took it.

    Rule 13 says a payment goes to the collector's own open shift, so a second cashier may
    collect on the same bill. What must not happen is the second payment landing in the first
    cashier's drawer, or the bill moving off it.
    """
    first = _open(world, "reception")
    second_shift = _open(world, "reception2")
    bill = _completion_bill(world)
    took = pay(world, bill.pk, 100_00, who="reception")
    assert took.status_code == 201, took.json()
    bill.refresh_from_db()
    assert bill.shift_id == first["id"]
    other = pay(world, bill.pk, 100_00, who="reception2")
    assert other.status_code == 201, other.json()
    bill.refresh_from_db()
    assert bill.shift_id == first["id"], "the bill stays on the drawer it was stamped to"
    rows = {p.created_by_id: p for p in Payment.objects.filter(invoice=bill)}
    assert rows[world["users"]["reception"].pk].shift_id == first["id"]
    assert rows[world["users"]["reception2"].pk].shift_id == second_shift["id"]
    assert rows[world["users"]["reception2"].pk].late_collection is False


def test_a_drawer_less_bill_can_be_voided(world):
    _open(world, "reception")
    bill = _completion_bill(world)
    r = world["c"]["owner"].post(
        f"/api/v1/invoices/{bill.pk}/void/", {"reason": "الإجراء اتسجل غلط"}, format="json"
    )
    assert r.status_code == 200, r.json()
    bill.refresh_from_db()
    assert bill.status == InvoiceStatus.VOID


def test_the_drawer_totals_come_from_payments_not_from_the_bills_on_it(world):
    """A bill sitting on a drawer with nothing paid moves no cash: the close is about money
    counted, not paper issued. This is the fact a new report could quietly break (Youssef,
    6 Dec)."""
    opened = _open(world, "reception")
    shift = Shift.objects.get(pk=opened["id"])
    bill = _completion_bill(world)
    before = shift_totals(shift)
    assert before["expected_cash_pt"] == 0
    # A bill with no drawer, unpaid, does not appear in this drawer's cash either.
    assert before["cash_collected_pt"] == 0
    took = pay(world, bill.pk, 100_00, who="reception")
    assert took.status_code == 201, took.json()
    after = shift_totals(shift)
    assert after["expected_cash_pt"] == 100_00
    assert after["cash_collected_pt"] == 100_00
