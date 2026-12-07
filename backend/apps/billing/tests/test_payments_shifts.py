"""MONEY-RULES 10-19, 20, 21."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.billing.models import Payment, RefundRequest, Shift
from apps.billing.tests.helpers import (
    approve_refund,
    code_of,
    draft,
    egp,
    issued,
    line,
    open_shift,
    pay,
    pay_refund,
    refund_now,
    refund_request,
)
from apps.core.errors import InvariantViolation
from apps.core.models import AuditLog

DAY = date.today()


# --- rule 10 ------------------------------------------------------------------------------------
def test_10_every_method_works_and_non_cash_needs_a_reference(world):
    open_shift(world)
    inv = issued(world, lines=[line(world, "CROWN")])  # 3200.00
    assert pay(world, inv["id"], 10_000, method="cash").status_code == 201
    for method in ("card", "vodafone_cash", "instapay", "orange_cash"):
        r = pay(world, inv["id"], 10_000, method=method)
        assert r.status_code == 400, method
        assert pay(world, inv["id"], 10_000, method=method, reference="TX-9981").status_code == 201


@pytest.mark.parametrize("method", ["fawry", "valu", "wallet", "", "CASH"])
def test_10_unknown_methods_are_refused(world, method):
    open_shift(world)
    inv = issued(world)
    assert pay(world, inv["id"], 1000, method=method, reference="r").status_code == 400


def test_10_amount_must_be_above_zero(world):
    open_shift(world)
    inv = issued(world)
    assert pay(world, inv["id"], 0).status_code == 400
    r = world["c"]["reception"].post(
        f"/api/v1/invoices/{inv['id']}/payments/",
        {"method": "cash", "amount": "-5.00"},
        format="json",
    )
    assert r.status_code == 400


# --- rule 11 ------------------------------------------------------------------------------------
def test_11_paid_never_exceeds_the_total_and_the_state_follows(world):
    open_shift(world)
    inv = issued(world)  # 850.00
    first = pay(world, inv["id"], 20_000).json()
    assert (
        first["paid"] == "200.00"
        and first["remaining"] == "650.00"
        and first["paid_state"] == "partial"
    )
    over = pay(world, inv["id"], 65_001)
    assert over.status_code == 409 and code_of(over) == "overpayment"
    assert over.json()["error"]["details"]["remaining_pt"] == 65_000
    done = pay(world, inv["id"], 65_000).json()
    assert done["paid_state"] == "paid" and done["remaining"] == "0.00"
    assert pay(world, inv["id"], 1).status_code == 409


# --- rule 12 ------------------------------------------------------------------------------------
def test_12_no_open_shift_means_no_payment(world):
    open_shift(world, "reception2")
    inv = issued(world, "reception2")
    r = pay(world, inv["id"], 1000, who="reception")
    assert r.status_code == 409 and code_of(r) == "no_open_shift"
    assert draft(world, who="reception").status_code == 409


def test_12_a_payment_row_is_never_edited(world):
    open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 1000)
    p = Payment.objects.get()
    p.amount_pt = 1
    with pytest.raises(InvariantViolation):
        p.save()
    assert Payment.objects.get().amount_pt == 1000


def test_12_a_payment_lands_in_the_collectors_shift_and_is_audited(world):
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 5000, payer_name="والدها")
    p = Payment.objects.get()
    assert p.shift_id == s["id"] and p.created_by_id == world["users"]["reception"].pk
    log = AuditLog.objects.filter(object_type="payment").get()
    assert log.after["amount_pt"] == 5000 and log.actor_id == p.created_by_id


# --- rule 13 ------------------------------------------------------------------------------------
def test_13_a_late_payment_goes_to_the_current_shift_flagged_never_the_closed_one(world):
    s1 = open_shift(world, "reception")
    inv = issued(world)
    assert pay(world, inv["id"], 30_000).status_code == 201
    # 550.00 of the bill is still owed, so the drawer cannot close on its own word: the branch
    # manager closes it on the record with a written reason, and the debt outlives the drawer.
    closed = world["c"]["manager"].post(
        f"/api/v1/shifts/{s1['id']}/close/",
        {"counted_cash": "300.00", "override_reason": "المريض هييجي يكمّل بكرة، والمدير موافق"},
        format="json",
    )
    assert closed.status_code == 200, closed.json()
    s2 = open_shift(world, "reception2")
    late = pay(world, inv["id"], 55_000, who="reception2", method="card", reference="A1")
    assert late.status_code == 201
    row = Payment.objects.order_by("-id").first()
    assert row.shift_id == s2["id"] and row.late_collection is True
    first = world["c"]["reception"].get(f"/api/v1/shifts/{s1['id']}/").json()
    assert first["cash_collected"] == "300.00" and first["by_method"]["card"]["net"] == "0.00"
    second = world["c"]["reception2"].get(f"/api/v1/shifts/{s2['id']}/").json()
    assert second["by_method"]["card"]["net"] == "550.00"
    assert second["late_collections"] == {"count": 1, "total": "550.00"}


def test_13_a_payment_in_another_open_shift_is_not_late(world):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    inv = issued(world, "reception")
    pay(world, inv["id"], 1000, who="reception2")
    row = Payment.objects.get()
    assert row.late_collection is False and row.shift.user_id == world["users"]["reception2"].pk


# --- rule 14 ------------------------------------------------------------------------------------
def test_14_a_refund_is_a_new_row_in_the_payers_open_shift(world):
    s1 = open_shift(world, "reception")
    inv = issued(world)
    pay(world, inv["id"], 50_000)
    pid = Payment.objects.get().pk
    # 350.00 of the bill is still owed, so the drawer closes on the branch manager's written word.
    shut = world["c"]["manager"].post(
        f"/api/v1/shifts/{s1['id']}/close/",
        {"counted_cash": "500.00", "override_reason": "الباقي هيتحصل بكرة، والمدير موافق"},
        format="json",
    )
    assert shut.status_code == 200, shut.json()
    s2 = open_shift(world, "reception")
    got = refund_now(world, pid, 12_000, "خدمة ملغاة")
    assert got["status"] == "paid" and got["amount"] == "120.00"
    assert world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()["paid"] == "380.00"
    rows = list(Payment.objects.order_by("id"))
    assert [x.kind for x in rows] == ["payment", "refund"] and rows[1].shift_id == s2["id"]
    assert rows[1].refund_of_id == pid and rows[1].method == "cash"
    assert rows[1].late_collection is True  # the invoice's own shift is closed (rule 13)
    closed = world["c"]["reception"].get(f"/api/v1/shifts/{s1['id']}/").json()
    assert closed["cash_collected"] == "500.00" and closed["cash_refunded"] == "0.00"
    mine = world["c"]["reception"].get(f"/api/v1/shifts/{s2['id']}/").json()
    assert mine["cash_refunded"] == "120.00" and mine["expected_cash"] == "-120.00"
    log = AuditLog.objects.filter(object_type="payment").latest("id")
    assert log.reason == "خدمة ملغاة" and log.after["refund_of"] == pid


def test_14_who_may_ask_approve_and_pay(world):
    open_shift(world, "reception")
    open_shift(world, "manager")
    inv = issued(world)
    pay(world, inv["id"], 50_000)
    pid = Payment.objects.get().pk
    # The desk asks and pays; it never answers its own ask.
    asked = refund_request(world, pid, 10_000, "reception")
    assert asked.status_code == 201, asked.json()
    rid = asked.json()["id"]
    mine = world["c"]["reception"].post(
        f"/api/v1/refund-requests/{rid}/decide/", {"decision": "approve"}, format="json"
    )
    assert mine.status_code == 403
    # The accountant has no part in a refund at all (Main, 6 Dec).
    assert refund_request(world, pid, 10_000, "accountant").status_code == 403
    # The reviewer answers, and never pays his own answer out.
    assert approve_refund(world, rid).status_code == 200
    assert pay_refund(world, rid, "auditor").status_code == 403
    assert pay_refund(world, rid).status_code == 200


def test_14_the_amount_is_capped_at_the_payment_and_one_open_ask_at_a_time(world):
    open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 50_000)
    pid = Payment.objects.get().pk
    big = refund_request(world, pid, 50_001)
    assert big.status_code == 409 and code_of(big) == "refund_too_big"
    assert refund_request(world, pid, 30_000).status_code == 201
    twice = refund_request(world, pid, 10_000)
    assert twice.status_code == 409 and code_of(twice) == "refund_already_requested"
    rid = RefundRequest.objects.latest("id").pk
    assert approve_refund(world, rid).status_code == 200
    assert pay_refund(world, rid).status_code == 200
    # What is left is what the cap counts now: 200.00.
    over = refund_request(world, pid, 20_001)
    assert over.status_code == 409 and code_of(over) == "refund_too_big"
    assert refund_request(world, pid, 20_000).status_code == 201


def test_14_an_approval_moves_no_money_and_the_payout_needs_a_drawer(world):
    open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 5000)
    pid = Payment.objects.get().pk
    asked = refund_request(world, pid, 100)
    assert asked.status_code == 201
    rid = asked.json()["id"]
    assert approve_refund(world, rid).status_code == 200
    # The manager has no drawer open: an approval is a promise, the payout is money (rule 39).
    assert code_of(pay_refund(world, rid, "manager")) == "no_open_shift"
    assert Payment.objects.filter(kind="refund").count() == 0
    open_shift(world, "manager")
    assert pay_refund(world, rid, "manager").status_code == 200
    refund_row = Payment.objects.filter(kind="refund").get()
    # A refund of a refund is not a thing: it is not found as a payment to give back.
    assert refund_request(world, refund_row.pk, 1).status_code == 404


def test_14_after_a_refund_the_invoice_can_be_paid_again_but_still_not_past_the_total(world):
    open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 85_000)
    pid = Payment.objects.get().pk
    refund_now(world, pid, 10_000, "خصم متأخر")
    assert pay(world, inv["id"], 10_001).status_code == 409
    assert pay(world, inv["id"], 10_000).status_code == 201


# --- rule 15 ------------------------------------------------------------------------------------
def plan(world, inv_id, parts, who="reception"):
    body = {"parts": [{"due_date": d.isoformat(), "amount": egp(a)} for d, a in parts]}
    return world["c"][who].put(f"/api/v1/invoices/{inv_id}/installments/", body, format="json")


def test_15_parts_must_add_up_and_dates_rise_and_not_be_past(world):
    open_shift(world)
    inv = issued(world, lines=[line(world, "CROWN")])  # 3200.00
    pay(world, inv["id"], 100_000)  # 1000 paid, 2200 owed
    d = DAY + timedelta(days=7)
    bad = plan(world, inv["id"], [(d, 100_000), (d + timedelta(days=30), 100_000)])
    assert bad.status_code == 409 and code_of(bad) == "plan_sum_mismatch"
    assert plan(world, inv["id"], [(d, 110_000), (d, 110_000)]).status_code == 400
    assert plan(world, inv["id"], [(DAY - timedelta(days=1), 220_000)]).status_code == 400
    ok = plan(world, inv["id"], [(d, 110_000), (d + timedelta(days=30), 110_000)])
    assert ok.status_code == 200
    j = ok.json()["installments"]
    assert [p["status"] for p in j["parts"]] == ["due", "due"] and j[
        "follow_up_date"
    ] == d.isoformat()
    assert ok.json()["paid"] == "1000.00"  # a plan moves no money


def test_15_only_recorded_payments_settle_parts_in_order(world):
    open_shift(world)
    inv = issued(world, lines=[line(world, "CROWN")])
    d1, d2 = DAY + timedelta(days=7), DAY + timedelta(days=37)
    plan(world, inv["id"], [(d1, 120_000), (d2, 200_000)])
    got = pay(world, inv["id"], 50_000).json()["installments"]
    assert [p["status"] for p in got["parts"]] == ["partial", "due"]
    assert got["parts"][0]["outstanding"] == "700.00"
    got = pay(world, inv["id"], 70_000).json()["installments"]
    assert [p["status"] for p in got["parts"]] == ["paid", "due"]
    assert got["follow_up_date"] == d2.isoformat()
    got = pay(world, inv["id"], 200_000).json()
    assert [p["status"] for p in got["installments"]["parts"]] == ["paid", "paid"]
    assert got["installments"]["follow_up_date"] is None and got["paid_state"] == "paid"


def test_15_overdue_is_derived_from_the_date_and_unpaid_parts(world, monkeypatch):
    open_shift(world)
    inv = issued(world, lines=[line(world, "CROWN")])
    d1, d2 = DAY + timedelta(days=7), DAY + timedelta(days=37)
    plan(world, inv["id"], [(d1, 120_000), (d2, 200_000)])
    later = DAY + timedelta(days=10)
    monkeypatch.setattr("apps.billing.services.installments.today_cairo", lambda: later)
    j = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()["installments"]
    assert j["overdue"] is True and j["overdue_amount"] == "1200.00"
    assert [p["overdue"] for p in j["parts"]] == [True, False]
    pay(world, inv["id"], 120_000)
    j = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()["installments"]
    assert j["overdue"] is False and j["follow_up_date"] == d2.isoformat()


def test_15_a_new_plan_replaces_the_old_and_keeps_it(world):
    from apps.billing.models import InstallmentPlan

    open_shift(world)
    inv = issued(world)
    d = DAY + timedelta(days=3)
    plan(world, inv["id"], [(d, 85_000)])
    plan(world, inv["id"], [(d, 40_000), (d + timedelta(days=10), 45_000)])
    assert InstallmentPlan.objects.filter(invoice_id=inv["id"]).count() == 2
    assert InstallmentPlan.objects.filter(invoice_id=inv["id"], is_active=True).count() == 1


# --- rules 16-18 --------------------------------------------------------------------------------
def test_16_one_open_shift_per_user_per_branch(world):
    open_shift(world)
    r = world["c"]["reception"].post(
        "/api/v1/shifts/", {"branch": world["branch"].pk}, format="json"
    )
    assert r.status_code == 409 and code_of(r) == "shift_already_open"


def test_16_expected_cash_variance_and_totals_per_method(world):
    s = open_shift(world, float_pt=50_000)
    a = issued(world, lines=[line(world, "CROWN")])
    pay(world, a["id"], 100_000)
    pay(world, a["id"], 50_000, method="card", reference="V1")
    pay(world, a["id"], 20_000, method="instapay", reference="IP1")
    open_shift(world, "manager")
    pid = Payment.objects.filter(method="cash").get().pk
    refund_now(world, pid, 10_000, "سبب", payer="manager")
    live = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert live["expected_cash"] == "1500.00"
    # The bill still owes 1500.00 after the refund, so the drawer closes on the manager's word.
    closed = world["c"]["manager"].post(
        f"/api/v1/shifts/{s['id']}/close/",
        {
            "counted_cash": "1490.50",
            "note": "ناقص",
            "override_reason": "الفاتورة لسه عليها باقي، والمدير قافل الدرج",
        },
        format="json",
    )
    assert closed.status_code == 200, closed.json()
    j = closed.json()
    assert j["is_open"] is False and j["variance"] == "-9.50" and j["expected_cash"] == "1500.00"
    assert (
        j["by_method"]["card"]["net"] == "500.00" and j["by_method"]["instapay"]["net"] == "200.00"
    )
    assert j["by_method"]["cash"]["net"] == "1000.00"


def test_16_the_refund_shows_in_the_payers_own_shift_cash(world):
    open_shift(world, "reception")
    a = issued(world)
    pay(world, a["id"], 85_000)
    sa = open_shift(world, "manager", float_pt=20_000)
    pid = Payment.objects.get().pk
    refund_now(world, pid, 5000, "سبب", payer="manager")
    j = world["c"]["manager"].get(f"/api/v1/shifts/{sa['id']}/").json()
    assert j["expected_cash"] == "150.00" and j["by_method"]["cash"]["refunds"] == "50.00"


def _advance(world, amount_pt, who="reception", method="cash", reference=""):
    body = {"patient": world["patient"], "method": method, "amount": egp(amount_pt)}
    if reference:
        body["reference"] = reference
    r = world["c"][who].post("/api/v1/advances/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def test_16_a_cash_deposit_is_cash_in_the_drawer(world):
    s = open_shift(world, float_pt=10_000)
    inv = issued(world)
    pay(world, inv["id"], 20_000)
    _advance(world, 50_000)
    j = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert j["cash_deposits"] == "500.00" and j["deposits"] == {"count": 1, "total": "500.00"}
    assert j["by_method"]["cash"]["deposits"] == "500.00"
    assert j["expected_cash"] == "800.00"  # 100.00 float + 200.00 paid + 500.00 deposit


def test_16_a_card_deposit_is_not_cash_in_the_drawer(world):
    s = open_shift(world, float_pt=0)
    _advance(world, 50_000, method="card", reference="TX-1")
    j = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert j["expected_cash"] == "0.00" and j["cash_deposits"] == "0.00"
    assert j["by_method"]["card"]["deposits"] == "500.00"


def test_16_the_close_matches_the_money_in_the_drawer_with_a_deposit_in_it(world):
    s = open_shift(world, float_pt=10_000)
    inv = issued(world)
    pay(world, inv["id"], 20_000)
    _advance(world, 50_000)
    # The rest of the bill goes on a card, so the drawer owes nothing and the close is about the
    # cash in it: what the close is actually testing.
    assert pay(world, inv["id"], 65_000, method="card", reference="C1").status_code == 201
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "800.00", "note": ""}, format="json"
    )
    assert closed.status_code == 200
    j = closed.json()
    assert j["expected_cash"] == "800.00" and j["variance"] == "0.00"
    snap = Shift.objects.get(pk=s["id"])
    assert snap.totals["cash_deposits_pt"] == 50_000 and snap.totals["deposits_count"] == 1


def test_16_a_closed_shift_keeps_its_deposit_when_the_patient_is_touched_later(world):
    s = open_shift(world, float_pt=0)
    _advance(world, 50_000)
    world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "500.00"}, format="json"
    )
    open_shift(world)
    _advance(world, 20_000)
    after = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert after["expected_cash"] == "500.00"
    assert after["deposits"] == {"count": 1, "total": "500.00"}
    snap = Shift.objects.get(pk=s["id"])
    assert snap.expected_cash_pt == 50_000 and snap.variance_pt == 0


def test_16_a_deposit_spent_on_an_invoice_is_not_counted_again(world):
    a = open_shift(world, float_pt=0)
    _advance(world, 50_000)
    world["c"]["reception"].post(
        f"/api/v1/shifts/{a['id']}/close/", {"counted_cash": "500.00"}, format="json"
    )
    b = open_shift(world, float_pt=0)
    inv = issued(world)
    assert inv["paid"] == "500.00" and inv["remaining"] == "350.00"
    pay(world, inv["id"], 35_000)
    spent = world["c"]["reception"].get(f"/api/v1/shifts/{b['id']}/").json()
    assert spent["cash_deposits"] == "0.00" and spent["expected_cash"] == "350.00"
    kept = world["c"]["reception"].get(f"/api/v1/shifts/{a['id']}/").json()
    assert kept["expected_cash"] == "500.00" and kept["deposits"]["count"] == 1


def test_17_a_closed_shift_takes_nothing_more_and_keeps_its_snapshot(world):
    s = open_shift(world)
    inv = issued(world)
    # The drawer must owe nothing before it can close (Youssef, 6 Dec), so the bill is settled.
    paid_pt = int(float(inv["total"]) * 100)
    assert pay(world, inv["id"], paid_pt).status_code == 201
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": inv["total"]}, format="json"
    )
    assert closed.status_code == 200, closed.json()
    r = pay(world, inv["id"], 1000)
    assert r.status_code == 409 and code_of(r) == "no_open_shift"
    assert draft(world).status_code == 409
    snap = Shift.objects.get(pk=s["id"])
    assert snap.expected_cash_pt == paid_pt and snap.variance_pt == 0
    again = world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "1.00"}, format="json"
    )
    assert again.status_code == 409 and code_of(again) == "shift_closed"
    assert Shift.objects.get(pk=s["id"]).counted_cash_pt == paid_pt


def test_17_a_draft_never_blocks_a_close(world):
    """An unissued draft holds no cash, so it is not the drawer's business (Youssef, 6 Dec)."""
    s = open_shift(world)
    draft(world)
    r = world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "0"}, format="json"
    )
    assert r.status_code == 200, r.json()
    assert r.json()["drafts"] == 1 and r.json()["is_open"] is False


def test_17_a_drawer_that_still_owes_names_the_patients_and_the_desk_cannot_close_it(world):
    s = open_shift(world)
    inv = issued(world)
    r = world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "0"}, format="json"
    )
    assert r.status_code == 409 and code_of(r) == "shift_unpaid_patients"
    details = r.json()["error"]["details"]
    assert details["can_override_close"] is False
    row = details["patients"][0]
    assert row["invoice_id"] == inv["id"] and row["invoice_number"] == inv["number"]
    assert row["owed"] == inv["total"] and row["name"]
    assert Shift.objects.get(pk=s["id"]).closed_at is None


def test_17_the_manager_closes_an_owing_drawer_on_the_record(world):
    s = open_shift(world)
    issued(world)
    body = {"counted_cash": "0", "override_reason": "المريض مشي وهو مش دافع، والمدير عارف"}
    # The cashier's own drawer, and it owes: her override reason buys her nothing.
    mine = world["c"]["reception"].post(f"/api/v1/shifts/{s['id']}/close/", body, format="json")
    assert mine.status_code == 409 and code_of(mine) == "shift_unpaid_patients"
    ok = world["c"]["manager"].post(f"/api/v1/shifts/{s['id']}/close/", body, format="json")
    assert ok.status_code == 200, ok.json()
    assert ok.json()["is_open"] is False
    from apps.core.models import AuditLog

    row = AuditLog.objects.filter(object_type="shift", object_id=s["id"]).order_by("-pk").first()
    assert row.reason.startswith("المريض مشي")
    assert row.after["override_reason"].startswith("المريض مشي")


def test_17_after_close_the_invoice_cannot_be_voided_or_edited(world):
    s = open_shift(world, "manager")
    inv = issued(world, "manager")
    paid_pt = int(float(inv["total"]) * 100)
    assert pay(world, inv["id"], paid_pt, who="manager").status_code == 201
    closed = world["c"]["manager"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": inv["total"]}, format="json"
    )
    assert closed.status_code == 200, closed.json()
    open_shift(world, "manager")
    r = world["c"]["manager"].post(
        f"/api/v1/invoices/{inv['id']}/void/", {"reason": "غلط"}, format="json"
    )
    assert r.status_code == 409 and code_of(r) == "shift_closed"
    assert (
        world["c"]["manager"]
        .put(
            f"/api/v1/invoices/{inv['id']}/",
            {"doctor": world["doctor"].pk, "lines": [line(world)]},
            format="json",
        )
        .status_code
        == 409
    )


def test_17_a_manager_closes_a_drawer_for_a_cashier_who_walked_out(world):
    """Youssef, 6 Dec: a cashier can leave mid-shift, so a clean drawer still needs a way out.

    The owner or the branch manager closes it on a written reason whether or not it owes, and that
    close writes the same audit row as the owing case.
    """
    s = open_shift(world, "reception")
    open_shift(world, "manager")
    body = {"counted_cash": "0", "override_reason": "الكاشير مشي في نص الشيفت، والمدير قفل الدرج"}
    ok = world["c"]["manager"].post(f"/api/v1/shifts/{s['id']}/close/", body, format="json")
    assert ok.status_code == 200, ok.json()
    assert ok.json()["is_open"] is False
    row = AuditLog.objects.filter(object_type="shift", object_id=s["id"]).order_by("-pk").first()
    assert row.after["override_reason"].startswith("الكاشير مشي")
    assert row.reason.startswith("الكاشير مشي")
    assert row.after["unpaid_patients"] == 0, "nothing owed, and it still closed on the record"


def test_17_only_the_cashier_closes_their_shift(world):
    s = open_shift(world, "reception")
    for who in ("manager", "reception2"):
        r = world["c"][who].post(
            f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "0"}, format="json"
        )
        assert r.status_code in (403, 404)
    assert Shift.objects.get(pk=s["id"]).closed_at is None


def test_18_the_manager_reviews_a_closed_shift_without_changing_numbers(world):
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 1000)
    # Settled by card: the drawer closes on the cashier's own word, and the review is what is
    # under test, not the close.
    assert pay(world, inv["id"], 84_000, method="card", reference="C1").status_code == 201
    early = world["c"]["manager"].post(f"/api/v1/shifts/{s['id']}/review/")
    assert early.status_code == 409
    world["c"]["reception"].post(
        f"/api/v1/shifts/{s['id']}/close/", {"counted_cash": "10.00"}, format="json"
    )
    r = world["c"]["manager"].post(f"/api/v1/shifts/{s['id']}/review/")
    assert r.status_code == 200 and r.json()["reviewed_by"] and r.json()["variance"] == "0.00"
    assert world["c"]["reception"].post(f"/api/v1/shifts/{s['id']}/review/").status_code == 403


# --- rule 19 ------------------------------------------------------------------------------------
def test_19_the_patient_balance_is_derived_from_invoices_and_payments(world):
    open_shift(world)

    def bal():
        return (
            world["c"]["reception"]
            .get(f"/api/v1/patients/{world['patient']}/balance/")
            .json()["balance"]
        )

    assert bal() == "0.00"
    a = issued(world)  # 850
    b = issued(world, lines=[line(world, "CROWN")])  # 3200
    assert bal() == "4050.00"
    draft(world)
    assert bal() == "4050.00"  # a draft is not owed yet
    pay(world, a["id"], 25_000)
    pay(world, b["id"], 320_000)
    assert bal() == "600.00"
    open_shift(world, "manager")
    world["c"]["manager"].post(
        f"/api/v1/invoices/{issued(world, 'manager')['id']}/void/", {"reason": "غلط"}, format="json"
    )
    assert bal() == "600.00"
    assert (
        world["c"]["reception"].get(f"/api/v1/invoices/{a['id']}/").json()["patient_balance"]
        == bal()
    )


# --- rules 20, 21 -------------------------------------------------------------------------------
def test_20_another_branch_is_a_404_for_every_money_endpoint(world, make_user):
    from apps.core.tests.helpers import logged_in_client

    open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 1000)
    pid = Payment.objects.get().pk
    other = logged_in_client(make_user("owner_like" if False else "branch_manager", ["SM"]))
    for method, url in [
        ("get", f"/api/v1/invoices/{inv['id']}/"),
        ("get", f"/api/v1/invoices/{inv['id']}/receipt/"),
        ("post", f"/api/v1/invoices/{inv['id']}/issue/"),
        ("post", f"/api/v1/invoices/{inv['id']}/void/"),
        ("post", f"/api/v1/invoices/{inv['id']}/payments/"),
        ("get", f"/api/v1/patients/{world['patient']}/balance/"),
        ("post", "/api/v1/refund-requests/new/"),
    ]:
        body = {}
        if url.endswith("/void/"):
            body = {"reason": "xxx"}
        elif url.endswith("/payments/"):
            body = {"method": "cash", "amount": "1.00"}
        elif url.endswith("/new/"):
            body = {"payment": pid, "amount": "1.00", "reason": "xxx"}
        r = getattr(other, method)(url, body, format="json")
        assert r.status_code in (403, 404), (url, r.status_code, r.json())
    assert other.get("/api/v1/invoices/").json() == []
    # A refund queue is a list too: another branch's asks are simply not in it.
    assert other.get("/api/v1/refund-requests/").json()["results"] == []


@pytest.mark.parametrize("who", ["doctor", "warehouse", "hr"])
def test_21_roles_without_money_rights_see_nothing(world, make_user, who):
    from apps.core.tests.helpers import logged_in_client

    c = logged_in_client(make_user(who, ["MI"]))
    assert c.get("/api/v1/invoices/").status_code == 403
    assert (
        c.post("/api/v1/shifts/", {"branch": world["branch"].pk}, format="json").status_code == 403
    )


def test_21_the_permission_table(world):
    c = world["c"]
    assert c["accountant"].get("/api/v1/invoices/").status_code == 200
    assert c["accountant"].post("/api/v1/invoices/", {}, format="json").status_code == 403
    open_shift(world, "accountant")
    open_shift(world)
    inv = issued(world)
    assert pay(world, inv["id"], 1000, who="accountant").status_code == 403
    assert c["reception"].get("/api/v1/shifts/").status_code == 200
    # A refund is three rights: the desk asks and pays, the reviewer answers, the accountant has
    # none of them (rule 39).
    assert c["reception"].post("/api/v1/refund-requests/new/", {}, format="json").status_code == 400
    assert (
        c["accountant"].post("/api/v1/refund-requests/new/", {}, format="json").status_code == 403
    )
    assert c["auditor"].get("/api/v1/refund-requests/").status_code == 200
    # The reviewer now holds reception's set whole (Youssef, 7 Dec), so he asks for refunds too:
    # an empty payload is a bad request, not a refusal.
    assert c["auditor"].post("/api/v1/refund-requests/new/", {}, format="json").status_code == 400


# --- rule 22 (payload; the 80 mm rendering is tested in the frontend) ----------------------------
def test_22_the_receipt_prints_server_numbers_for_the_chosen_payment(world):
    open_shift(world)
    inv = issued(world, lines=[line(world, "FILL"), line(world, "EXAM", 2)])  # 850 + 300
    pay(world, inv["id"], 50_000, method="card", reference="TX-1", payer_name="والدها")
    pay(world, inv["id"], 15_000)
    first = Payment.objects.filter(method="card").get().pk
    r = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/?payment={first}")
    j = r.json()
    assert r.status_code == 200 and j["barcode"] == j["number"] == inv["number"]
    assert j["gross"] == "1150.00" and j["total"] == "1150.00" and j["paid"] == "650.00"
    assert j["remaining"] == "500.00"
    assert j["payment"]["method"] == "card" and j["payment"]["amount"] == "500.00"
    assert j["payment"]["reference"] == "TX-1" and j["payment"]["cashier"]
    assert [x["total"] for x in j["lines"]] == ["850.00", "300.00"]
    assert j["patient"]["file_number"].startswith("MI-")
    latest = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/").json()
    assert latest["payment"]["method"] == "cash"
    assert (
        world["c"]["reception"]
        .get(f"/api/v1/invoices/{inv['id']}/receipt/?payment=999999")
        .status_code
        == 404
    )


def test_22_an_invoice_with_nothing_collected_has_no_receipt(world):
    """A collection receipt prints a payment (Main, 5 Dec). The screen refuses to show one, and the
    server refuses to hand one out, so the rule cannot be bypassed with the URL."""
    open_shift(world)
    inv = issued(world, lines=[line(world, "FILL")])
    r = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/")
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "no_payment_to_print"

    pay(world, inv["id"], 85_000)
    again = world["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/")
    assert again.status_code == 200, again.json()
    assert again.json()["payment"]["amount"] == "850.00"
