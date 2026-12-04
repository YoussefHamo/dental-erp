"""Reviewer follow-ups on slice 3: plan drift, late refunds, audit rows, plan permission."""

from __future__ import annotations

from datetime import timedelta

import pytest

from apps.billing.services.common import today_cairo
from apps.billing.tests.helpers import egp, issued, open_shift, pay
from apps.core.models import AuditLog

pytestmark = pytest.mark.django_db


def plan(world, who, invoice_id, parts):
    body = {
        "parts": [
            {"due_date": (today_cairo() + timedelta(days=d)).isoformat(), "amount": egp(a)}
            for d, a in parts
        ]
    }
    return world["c"][who].put(f"/api/v1/invoices/{invoice_id}/installments/", body, format="json")


def test_15_the_accountant_can_set_a_plan_like_reception_and_manager(world):
    open_shift(world)
    inv = issued(world)  # 850.00
    for who in ("accountant", "reception", "manager"):
        r = plan(world, who, inv["id"], [(10, 40_000), (20, 45_000)])
        assert r.status_code == 200, (who, r.json())


def test_15_refunding_money_paid_before_the_plan_flags_it_for_replanning(world):
    open_shift(world)
    open_shift(world, "accountant")
    inv = issued(world)  # 850.00
    p = pay(world, inv["id"], 30_000).json()
    plan(world, "reception", inv["id"], [(10, 55_000)])
    first = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()
    assert first["installments"]["needs_replan"] is False
    pid = p["payments"][0]["id"]
    r = world["c"]["accountant"].post(
        f"/api/v1/payments/{pid}/refund/",
        {"amount": "300.00", "reason": "wrong card"},
        format="json",
    )
    assert r.status_code in (200, 201), r.json()
    after = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()
    assert after["remaining"] == "850.00"
    assert after["installments"]["needs_replan"] is True
    assert after["installments"]["uncovered_amount"] == "300.00"
    assert after["installments"]["follow_up_date"] == today_cairo().isoformat()
    # a fresh plan for the true balance clears the flag
    assert plan(world, "reception", inv["id"], [(10, 85_000)]).status_code == 200
    again = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()
    assert again["installments"]["needs_replan"] is False


def test_15_refunding_a_plan_part_just_reopens_it(world):
    open_shift(world)
    open_shift(world, "accountant")
    inv = issued(world)
    plan(world, "reception", inv["id"], [(10, 85_000)])
    p = pay(world, inv["id"], 20_000).json()
    pid = p["payments"][0]["id"]
    world["c"]["accountant"].post(
        f"/api/v1/payments/{pid}/refund/", {"amount": "200.00", "reason": "mistake"}, format="json"
    )
    after = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()
    assert after["installments"]["needs_replan"] is False
    assert after["installments"]["parts"][0]["status"] == "due"


def test_17_a_refund_on_a_closed_shift_carries_the_late_flag_and_shows_on_the_close(world):
    s1 = open_shift(world, float_pt=0)
    inv = issued(world)
    p = pay(world, inv["id"], 85_000).json()
    c = world["c"]["reception"].post(
        f"/api/v1/shifts/{s1['id']}/close/", {"counted_cash": "850.00", "note": ""}, format="json"
    )
    assert c.status_code == 200, c.json()
    acc = open_shift(world, "accountant")
    r = world["c"]["accountant"].post(
        f"/api/v1/payments/{p['payments'][0]['id']}/refund/",
        {"amount": "100.00", "reason": "price error"},
        format="json",
    )
    assert r.status_code in (200, 201), r.json()
    row = [x for x in r.json()["payments"] if x["kind"] == "refund"][0]
    assert row["late_collection"] is True and row["shift"] == acc["id"]
    cur = world["c"]["accountant"].get(f"/api/v1/shifts/{acc['id']}/").json()
    assert cur["late_refunds"] == {"count": 1, "total": "100.00"}
    assert cur["late_collections"]["count"] == 0
    assert cur["cash_refunded"] == "100.00"


def test_8_audit_rows_reconstruct_the_money_state_alone(world):
    open_shift(world)
    inv = issued(world)
    issue_row = (
        AuditLog.objects.filter(object_type="invoice", object_id=inv["id"]).order_by("-id").first()
    )
    assert issue_row.after["number"] == inv["number"]
    assert issue_row.after["total_pt"] == 85_000 and issue_row.after["remaining_pt"] == 85_000
    assert {"gross_pt", "discount_pt", "invoice_discount_pt", "shift"} <= set(issue_row.after)
    p = pay(world, inv["id"], 30_000).json()
    prow = AuditLog.objects.get(object_type="payment", object_id=p["payments"][0]["id"])
    assert (
        prow.after["invoice_total_pt"],
        prow.after["invoice_paid_pt"],
        prow.after["invoice_remaining_pt"],
    ) == (85_000, 30_000, 55_000)
