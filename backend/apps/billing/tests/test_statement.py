"""The patient's statement: his own money, oldest first, and the balance after every row.

The arithmetic is the whole point: a reversal takes back what its charge added, a line with no
chart entry is the patient's whole amount, and a deposit counts once when it is taken and not again
when it pays a bill.
"""

from __future__ import annotations

import pytest

from apps.billing.models import Invoice, InvoiceLine, LineKind
from apps.billing.selectors import patient_balance_pt
from apps.billing.services import advances, statement
from apps.billing.tests.helpers import egp, issued, open_shift, pay
from apps.patients.models import Patient

pytestmark = pytest.mark.django_db


def rows_for(patient_id):
    return statement.patient_statement(patient_id)


def test_a_line_with_no_chart_entry_is_the_patients_whole_amount(seeded, world):
    open_shift(world)
    issued(world)

    data = rows_for(world["patient"])

    assert [(r["kind"], r["amount_pt"]) for r in data["rows"]] == [("charge", 85_000)]
    assert data["totals"] == {"charged_pt": 85_000, "paid_pt": 0, "remaining_pt": 85_000}


def test_a_reversal_subtracts_what_its_charge_added(seeded, world):
    open_shift(world)
    invoice = Invoice.objects.get(pk=issued(world)["id"])
    charge = invoice.lines.get()
    InvoiceLine.objects.create(
        invoice=invoice,
        position=2,
        procedure=charge.procedure,
        name_ar=charge.name_ar,
        doctor=charge.doctor,
        price=charge.price,
        unit_price_pt=charge.unit_price_pt,
        total_pt=charge.total_pt,
        kind=LineKind.REVERSAL,
        reversal_of=charge,
    )

    data = rows_for(world["patient"])

    assert [r["kind"] for r in data["rows"]] == ["charge", "reversal"]
    assert [r["balance_pt"] for r in data["rows"]] == [85_000, 0]
    assert data["totals"] == {"charged_pt": 0, "paid_pt": 0, "remaining_pt": 0}


def test_a_deposit_counts_once_when_taken_and_not_again_when_it_pays_a_bill(seeded, world):
    open_shift(world)
    advances.take_advance(
        user=world["users"]["reception"],
        patient=Patient.objects.get(pk=world["patient"]),
        method="cash",
        amount_pt=50_000,
    )
    issued(world)

    data = rows_for(world["patient"])

    by_kind = {r["kind"]: r for r in data["rows"]}
    # The deposit was taken before the bill was issued, so it comes first: the rows follow the
    # moment the money moved, and the balance column says he stood at -500.00 until the bill.
    assert [r["kind"] for r in data["rows"]] == ["advance", "charge", "advance_used"]
    assert [r["balance_pt"] for r in data["rows"]] == [-50_000, 35_000, 35_000]
    # The deposit is money in, and its use says where it went without moving the balance again.
    assert by_kind["advance"]["amount_pt"] == -50_000
    assert by_kind["advance_used"]["counts"] is False
    assert by_kind["advance_used"]["amount_pt"] == 50_000
    assert data["totals"] == {"charged_pt": 85_000, "paid_pt": 50_000, "remaining_pt": 35_000}


def test_a_patient_with_nothing_on_account_has_no_rows(seeded, world):
    data = rows_for(world["patient"])

    assert data["rows"] == []
    assert data["totals"] == {"charged_pt": 0, "paid_pt": 0, "remaining_pt": 0}


def test_the_statement_is_served_for_the_patient(seeded, world):
    open_shift(world)
    invoice_id = issued(world)["id"]
    pay(world, invoice_id, 20_000)

    r = world["c"]["reception"].get(f"/api/v1/patients/{world['patient']}/statement/")

    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["patient"] == world["patient"]
    assert body["totals"] == {"charged": egp(85_000), "paid": egp(20_000), "remaining": egp(65_000)}
    assert [row["kind"] for row in body["rows"]] == ["charge", "payment"]


def test_the_statement_needs_a_signed_in_reader(seeded, world):
    from rest_framework.test import APIClient

    r = APIClient().get(f"/api/v1/patients/{world['patient']}/statement/")

    assert r.status_code in (401, 403)


def test_another_branch_patient_is_not_readable_from_this_one(seeded, world):
    from apps.core.models import Branch
    from apps.patients.tests.helpers import payload

    other = Branch.objects.get(code="SM")
    created = world["c"]["owner"].post(
        "/api/v1/patients/",
        {**payload(phone_raw="0100 999 0001"), "branch": other.pk},
        format="json",
    )
    assert created.status_code == 201, created.json()
    elsewhere = created.json()["id"]

    # Reception is pinned to MI: another branch's patient does not exist for them (IDOR).
    assert (
        world["c"]["reception"].get(f"/api/v1/patients/{elsewhere}/statement/").status_code == 404
    )
    # The owner reads every branch, so the same URL is a statement for him.
    assert world["c"]["owner"].get(f"/api/v1/patients/{elsewhere}/statement/").status_code == 200


def test_a_discount_on_the_bill_comes_off_what_the_statement_owes(seeded, world):
    """The bill's own discount is in the bill's total, and the balance reads that total. A
    statement that ignored it would print a balance higher than the real one (reviewer, 7 Dec)."""
    # Reception cannot give a discount and the manager has a limit, so the owner gives this one;
    # reception takes the payment. Each of them needs their own drawer for the part they do.
    open_shift(world, "owner")
    open_shift(world, "reception")
    invoice = issued(
        world, who="owner", invoice_discount="100.00", discount_reason="خصم على الإجمالي"
    )
    pay(world, invoice["id"], 50_000, who="reception")

    data = rows_for(world["patient"])

    assert [r["kind"] for r in data["rows"]] == ["charge", "discount", "payment"]
    assert data["rows"][1]["amount_pt"] == -10_000
    assert [r["balance_pt"] for r in data["rows"]] == [85_000, 75_000, 25_000]
    assert data["totals"] == {"charged_pt": 75_000, "paid_pt": 50_000, "remaining_pt": 25_000}
    assert data["totals"]["remaining_pt"] == patient_balance_pt(
        world["users"]["owner"], world["patient"]
    )
