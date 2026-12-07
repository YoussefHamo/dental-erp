"""A bill's own paper, built from the ledger: as issued, and what has been paid against it.

The bill's own figures are the ones that stood when it was issued, so an undo after the fact does
not rewrite the paper; what is left on it is current and says so (Main, 8 Dec).
"""

from __future__ import annotations

import pytest

from apps.billing.tests.helpers import issued, open_shift, pay

pytestmark = pytest.mark.django_db


def paper(world, invoice_id):
    r = world["c"]["reception"].get(f"/api/v1/invoices/{invoice_id}/bill/")
    assert r.status_code == 200, r.json()
    return r.json()


def test_a_bill_with_nothing_paid(world):
    open_shift(world)
    inv = issued(world)  # 850.00

    data = paper(world, inv["id"])
    assert data["invoice"]["number"] == inv["number"]
    assert len(data["lines"]) == 1
    assert data["total"] == "850.00"
    assert data["paid"] == "0.00"
    assert data["payments"] == []
    assert data["remaining_now"] == "850.00"


def test_a_bill_paid_in_two_payments(world):
    open_shift(world)
    inv = issued(world)
    assert pay(world, inv["id"], 50_000).status_code == 201
    assert pay(world, inv["id"], 35_000).status_code == 201

    data = paper(world, inv["id"])
    assert [p["amount"] for p in data["payments"]] == ["500.00", "350.00"]
    assert all(p["shift"] is not None for p in data["payments"])
    assert data["paid"] == "850.00"
    assert data["remaining_now"] == "0.00"


def test_a_bill_with_a_discount(world):
    open_shift(world, "owner")
    inv = issued(world, who="owner", invoice_discount="100.00", discount_reason="خصم على الإجمالي")

    data = paper(world, inv["id"])
    assert data["gross"] == "850.00"
    assert data["invoice_discount"] == "100.00"
    assert data["total"] == "750.00"
    assert data["remaining_now"] == "750.00"
