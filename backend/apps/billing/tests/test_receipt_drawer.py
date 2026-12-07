"""The drawer on a payment row and on its receipt, and the balance as of the payment.

A payment already names its shift, and the shift is the drawer ("one cashier's drawer in one
branch, from open to close"), so nothing new is stored to say which drawer took the money. What
the receipt must not do is print the bill's remaining today: it prints what the patient still owed
right after that payment, read off the statement's own running balance (Main, 7 Dec).
"""

from __future__ import annotations

from datetime import datetime
from datetime import timezone as dt_timezone

import pytest

from apps.appointments.models import Counter
from apps.billing.models import Payment
from apps.billing.tests.helpers import issued, line, pay, refund_now

pytestmark = pytest.mark.django_db


def a_counter(world, name="درج 1"):
    return Counter.objects.create(branch=world["branch"], name_ar=name)


def open_shift(world, who="reception", at=None):
    body = {"branch": world["branch"].pk, "opening_float": "0.00"}
    if at is not None:
        body["counter"] = at.pk
    r = world["c"][who].post("/api/v1/shifts/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def statement(world):
    r = world["c"]["reception"].get(f"/api/v1/patients/{world['patient']}/statement/")
    assert r.status_code == 200, r.json()
    return r.json()


def payment_rows(world):
    return [row for row in statement(world)["rows"] if row["kind"] in ("payment", "refund")]


def receipt(world, invoice_id, payment_id, who="reception"):
    r = world["c"][who].get(f"/api/v1/invoices/{invoice_id}/receipt/?payment={payment_id}")
    assert r.status_code == 200, r.json()
    return r.json()


def test_a_payment_row_names_the_shift_and_the_drawer_it_landed_in(world):
    shift = open_shift(world, at=a_counter(world))
    inv = issued(world)
    paid = pay(world, inv["id"], 50_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]

    row = payment_rows(world)[0]
    assert row["payment_id"] == payment_id
    assert row["invoice_id"] == inv["id"]
    assert row["shift"]["id"] == shift["id"]
    assert row["shift"]["cashier"] == world["users"]["reception"].full_name
    assert row["shift"]["counter"] == "درج 1"
    assert row["shift"]["is_open"] is True


def test_a_payment_row_in_a_shift_with_no_counter_says_so(world):
    # A branch that runs no counters is the ordinary centre: every shift there has no counter, and
    # the drawer is still the shift. The row must say that rather than print an empty drawer.
    shift = open_shift(world)
    assert shift["counter"] is None
    inv = issued(world)
    paid = pay(world, inv["id"], 10_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]

    row = {row["payment_id"]: row for row in payment_rows(world)}[payment_id]
    assert row["shift"]["id"] == shift["id"]
    assert row["shift"]["counter"] is None
    assert row["shift"]["cashier"] == world["users"]["reception"].full_name
    assert receipt(world, inv["id"], payment_id)["drawer"]["counter"] is None


def test_the_receipt_prints_what_was_left_after_that_payment_not_today(world):
    open_shift(world, at=a_counter(world))
    inv = issued(world)  # 850.00
    paid = pay(world, inv["id"], 50_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]

    first = receipt(world, inv["id"], payment_id)
    assert first["remaining_after"] == "350.00"
    assert first["payment"]["amount"] == "500.00"

    # A charge that lands afterwards moves what he owes today. The receipt for the payment that
    # was already taken must not move with it.
    issued(world, lines=[line(world, "EXAM")])  # 150.00
    assert statement(world)["totals"]["remaining"] == "500.00"
    again = receipt(world, inv["id"], payment_id)
    assert again["remaining_after"] == "350.00"
    assert again["remaining_after"] != statement(world)["totals"]["remaining"]


def test_a_refund_receipt_carries_its_drawer_and_the_balance_after_it(world):
    shift = open_shift(world, at=a_counter(world))
    inv = issued(world)
    paid = pay(world, inv["id"], 50_000)
    assert paid.status_code == 201, paid.json()
    done = refund_now(world, paid.json()["payments"][-1]["id"], 20_000)

    data = receipt(world, inv["id"], done["paid_payment"])
    assert data["title"] == "إيصال استرداد"
    assert data["payment"]["voucher"] is True
    assert data["payment"]["kind"] == "refund"
    assert data["drawer"]["id"] == shift["id"]
    assert data["drawer"]["counter"] == "درج 1"
    # 850 charged, 500 paid, then 200 handed back: what was left after the refund.
    assert data["remaining_after"] == "550.00"


def test_a_receipt_for_a_payment_in_a_shift_that_has_closed(world):
    shift = open_shift(world, at=a_counter(world))
    inv = issued(world)
    paid = pay(world, inv["id"], 85_000)  # the bill paid in full, so the drawer can close
    assert paid.status_code == 201, paid.json()
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{shift['id']}/close/", {"counted_cash": "850.00"}, format="json"
    )
    assert closed.status_code == 200, closed.json()

    data = receipt(world, inv["id"], paid.json()["payments"][-1]["id"])
    assert data["drawer"]["id"] == shift["id"]
    assert data["drawer"]["is_open"] is False
    assert data["drawer"]["closed_at"] is not None
    assert data["drawer"]["opened_at"] == shift["opened_at"]
    assert data["remaining_after"] == "0.00"


def test_a_later_payment_leaves_an_earlier_receipt_untouched(world):
    open_shift(world, at=a_counter(world))
    inv = issued(world)  # 850.00
    paid = pay(world, inv["id"], 50_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]

    before = receipt(world, inv["id"], payment_id)
    # The rest of the bill is paid afterwards. Not one figure on the first receipt may move: it is
    # a paper for the moment the 500 was taken (Main, 7 Dec).
    later = pay(world, inv["id"], 35_000)
    assert later.status_code == 201, later.json()

    after = receipt(world, inv["id"], payment_id)
    # Every figure the paper prints. The payload also carries the bill's own paid/credit/remaining
    # as of now for the screens; Receipt.tsx prints none of them.
    printed = (
        "gross",
        "discount",
        "total",
        "bill_remaining_after",
        "remaining_after",
        "payment",
        "drawer",
        "lines",
    )
    assert {k: after[k] for k in printed} == {k: before[k] for k in printed}
    assert after["total"] == "850.00"
    assert after["bill_remaining_after"] == "350.00"
    assert after["remaining_after"] == "350.00"


def test_a_payment_after_midnight_is_dated_by_the_clinic_day(world):
    # 00:30 in Cairo is 22:30 UTC the day before. The row belongs to the Cairo day, or the desk
    # reads tonight's money under yesterday (reviewer, 7 Dec).
    open_shift(world, at=a_counter(world))
    inv = issued(world)
    paid = pay(world, inv["id"], 50_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]
    Payment.objects.filter(pk=payment_id).update(
        received_at=datetime(2026, 12, 7, 22, 30, tzinfo=dt_timezone.utc)
    )

    row = {row["payment_id"]: row for row in payment_rows(world)}[payment_id]
    assert row["date"] == "2026-12-08"
