"""A receipt reprinted after the procedure was undone still says what was true when it was taken.

Bill 3000, 500 paid, then the doctor's undo. The reprint must not carry the reversal line, which
the patient never saw, and both balances must be the ones that stood at the payment (reviewer,
7 Dec).
"""

from __future__ import annotations

import pytest

from apps.billing.tests.helpers import pay
from apps.chart.tests.test_undo_money import approve, complete, invoiced
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db


@pytest.fixture
def patient(world):
    body = payload(full_name="هالة سامي", phone_raw="0122 720 0009")
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def test_an_undo_after_the_payment_leaves_the_reprint_alone(world, patient, priced_type):
    entry = complete(world, patient, priced_type, tooth="16")
    inv = invoiced(world, patient, entry)  # 3000.00, issued
    paid = pay(world, inv.pk, 50_000)
    assert paid.status_code == 201, paid.json()
    payment_id = paid.json()["payments"][-1]["id"]
    url = f"/api/v1/invoices/{inv.pk}/receipt/?payment={payment_id}"

    before = world["c"]["reception"].get(url)
    assert before.status_code == 200, before.json()
    before = before.json()
    assert before["total"] == "3000.00"
    assert before["bill_remaining_after"] == "2500.00"
    assert before["remaining_after"] == "2500.00"
    assert len(before["lines"]) == 1

    approve(world, entry)  # the undo lands: a reversal line on the bill

    after = world["c"]["reception"].get(url)
    assert after.status_code == 200, after.json()
    after = after.json()
    # The reversal was never on the paper the patient holds, so it cannot appear on a reprint.
    assert after["lines"] == before["lines"]
    assert after["total"] == "3000.00"
    assert after["bill_remaining_after"] == "2500.00"
    assert after["remaining_after"] == "2500.00"
