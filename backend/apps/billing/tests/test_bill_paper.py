"""A bill's own paper, built from the ledger: as issued, and what has been paid against it.

The bill's own figures are the ones that stood when it was issued, so an undo after the fact does
not rewrite the paper; what is left on it is current and says so (Main, 8 Dec).
"""

from __future__ import annotations

import pytest

from apps.billing.models import InvoiceLine, LineKind
from apps.billing.services.invoices import apply_totals, totals_from_lines
from apps.billing.tests.helpers import draft, issued, line, open_shift, pay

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


def test_a_draft_bill_prints_its_own_lines(world):
    """A draft has no issue moment yet, and its row is written before its lines: the paper is the
    bill's lines as they stand now, not an empty page (review, 8 Dec)."""
    open_shift(world)
    r = draft(world)
    assert r.status_code == 201, r.json()
    inv = r.json()

    data = paper(world, inv["id"])
    assert len(data["lines"]) == 1
    assert data["total"] == "850.00"
    assert data["remaining_now"] == "850.00"
    assert data["invoice"]["status"] == "draft"


def test_a_void_bill_asks_for_nothing(world):
    """A cancelled bill prints what it was, and says it is cancelled: asking for 850 on a cancelled
    invoice is a bill the desk would chase by mistake (review, 8 Dec)."""
    open_shift(world)
    open_shift(world, "manager")
    inv = issued(world, who="manager")
    v = world["c"]["manager"].post(
        f"/api/v1/invoices/{inv['id']}/void/", {"reason": "خطأ في الإدخال"}, format="json"
    )
    assert v.status_code == 200, v.json()

    data = paper(world, inv["id"])
    assert data["total"] == "850.00"
    assert data["remaining_now"] == "0.00"
    assert data["is_void"] is True
    assert data["changed_after_issue"] is True


def test_a_reversal_of_a_discounted_line_prints_the_net_that_closes(world):
    """L1. The reversal stores its charge's net, and the paper prints that net negative, so the
    lines' own arithmetic still closes when a charge carries a quantity or a line discount. The
    docstring promised this; printing quantity x price only agreed while every charge was 1 x price
    with no discount (review, 8 Dec)."""
    open_shift(world, "owner")
    inv = issued(
        world,
        who="owner",
        lines=[line(world, "FILL", quantity=2, discount="100.00", discount_reason="خصم بند")],
    )
    charge = InvoiceLine.objects.get(invoice_id=inv["id"], kind=LineKind.CHARGE)
    InvoiceLine.objects.create(
        invoice_id=inv["id"],
        position=charge.position + 1,
        procedure_id=charge.procedure_id,
        name_ar=charge.name_ar,
        tooth=charge.tooth,
        doctor_id=charge.doctor_id,
        price_id=charge.price_id,
        quantity=1,
        unit_price_pt=charge.unit_price_pt,
        discount_pt=0,
        total_pt=charge.total_pt,
        kind=LineKind.REVERSAL,
        reversal_of=charge,
    )
    # The undo recomputes the invoice off its lines and saves it; do the same here, so the paper is
    # read against an end state and not against a stale row (review, 8 Dec).
    invoice = charge.invoice
    apply_totals(invoice, totals_from_lines(invoice))
    invoice.save(update_fields=["gross_pt", "discount_pt", "total_pt"])

    data = paper(world, inv["id"])
    assert len(data["lines"]) == 2

    def pt(text: str) -> int:
        return int(text.replace(".", ""))

    nets = sum(pt(ln["total"]) - pt(ln["discount"]) for ln in data["lines"])
    gross_minus_discounts = pt(data["gross"]) - pt(data["line_discount"])
    assert nets == gross_minus_discounts == 0
    assert data["total"] == "0.00"
    # And the end state agrees: the invoice owes nothing and holds no credit.
    assert data["remaining_now"] == "0.00"
    assert data["credit"] == "0.00"
