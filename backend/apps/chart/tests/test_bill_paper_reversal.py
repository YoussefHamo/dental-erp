"""A bill's own paper does not grow a line after the fact.

The doctor's undo lands a reversal on the bill. The bill's paper is what was issued, so a reprint
still shows the line the patient saw and the total it carried (Main, 8 Dec).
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


def test_a_bill_with_a_reversal_on_it_still_prints_as_issued(world, patient, priced_type):
    # invoiced() opens the desk's drawer: the completion, the issue and the undo all need one.
    entry = complete(world, patient, priced_type, tooth="16")
    inv = invoiced(world, patient, entry)
    from apps.billing.tests.helpers import pay

    assert pay(world, inv.pk, 50_000).status_code == 201
    before = paper(world, inv.pk)
    assert len(before["lines"]) == 1
    assert before["total"] == "3000.00"
    assert before["remaining_now"] == "2500.00"

    approve(world, entry)

    after = paper(world, inv.pk)
    assert after["lines"] == before["lines"]
    assert after["total"] == "3000.00"
    # What is left is the invoice's own current figure, not this paper's as-issued arithmetic: the
    # work was undone, so the bill owes nothing and the clinic holds the patient's 500.
    assert after["remaining_now"] == "0.00"
    assert after["credit"] == "500.00"
    # And the paper says the bill changed after it was issued, rather than leaving the reader to
    # discover it.
    assert after["changed_after_issue"] is True
