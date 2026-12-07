"""The paper prints the reversal, so its own arithmetic closes.

The doctor's undo lands a reversal on the bill after it was issued. The paper has to print it: a
paper that says 3,000 while the ledger says nothing is owed contradicts the system that printed it
(review, 8 Dec). The reversal prints negative, the lines add up to the printed gross, and the
figures that moved carry it in words.
"""

from __future__ import annotations

import pytest

from apps.chart.tests.test_undo_money import approve, complete, invoiced
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db


@pytest.fixture
def patient(world):
    body = payload(full_name="هالة سامي", phone_raw="0122 720 0007")
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def paper(world, invoice_id):
    r = world["c"]["reception"].get(f"/api/v1/invoices/{invoice_id}/bill/")
    assert r.status_code == 200, r.json()
    return r.json()


def test_a_bill_with_a_reversal_on_it_prints_the_reversal_and_closes(world, patient, priced_type):
    # invoiced() opens the desk's drawer: the completion, the issue and the undo all need one.
    entry = complete(world, patient, priced_type, tooth="16")
    inv = invoiced(world, patient, entry)
    from apps.billing.tests.helpers import pay

    assert pay(world, inv.pk, 50_000).status_code == 201
    before = paper(world, inv.pk)
    assert len(before["lines"]) == 1
    assert before["gross"] == "3000.00"
    assert before["total"] == "3000.00"
    assert before["remaining_now"] == "2500.00"
    assert before["changed_after_issue"] is False

    approve(world, entry)

    after = paper(world, inv.pk)
    # The reversal is on the paper, negative, and the printed lines add up to the printed gross.
    assert len(after["lines"]) == 2
    assert after["lines"][0]["total"] == "3000.00"
    assert after["lines"][1]["is_reversal"] is True
    assert after["lines"][1]["total"] == "-3000.00"
    assert sum(int(line["total"].split(".")[0]) for line in after["lines"]) == 0
    assert after["gross"] == "0.00"
    assert after["total"] == "0.00"
    # And the figures that moved agree with the invoice's own: nothing owed, 500 held.
    assert after["paid"] == "500.00"
    assert after["credit"] == "500.00"
    assert after["remaining_now"] == "0.00"
    assert after["changed_after_issue"] is True
    assert after["cancelled"] == "3000.00"
