"""النقص: what the claim asked for and the payer did not pay (spec 04, point 12 of the model).

The shortfall is read off the answered lines, never typed in: a line waiting on the company is not
short, a line answered for less carries its own difference, and the batch carries the sum.
"""

# ruff: noqa: F811  (fixtures reused from test_approvals are also test arguments)

from __future__ import annotations

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.billing.selectors import patient_balance_pt
from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.insurance.models import ClaimBatchStatus, ClaimLineStatus, EntryAdjustment
from apps.insurance.services import claims as claim_service
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    priced_type,
    reviewer,
    world,
)
from apps.insurance.tests.test_claims import (  # noqa: F401  (reused helpers)
    company_patient,
    completed_entry,
    month_start,
)

pytestmark = pytest.mark.django_db


def build(world, reviewer, priced_type, teeth=("16",)):
    """Completed and decided procedures, pulled into one submitted claim."""
    company, patient_id = company_patient(world)
    entries = [
        completed_entry(world, reviewer, priced_type, patient_id, tooth=tooth, status="approved")
        for tooth in teeth
    ]
    owner = world["users"]["owner"]
    batch = claim_service.open_batch(user=owner, company_id=company.pk, month=month_start())
    claim_service.submit_batch(user=owner, batch_id=batch.pk)
    batch.refresh_from_db()
    return entries, batch, patient_id, owner


def answer(world, line, **body):
    return world["c"]["owner"].post(f"/api/v1/claims/lines/{line.pk}/settle/", body, format="json")


def read_batch(world, batch):
    r = world["c"]["owner"].get(f"/api/v1/claims/{batch.pk}/")
    assert r.status_code == 200, r.json()
    return r.json()


def test_a_short_line_shows_the_difference_it_moved_to_the_patient(world, priced_type, reviewer):
    entries, batch, patient_id, owner = build(world, reviewer, priced_type)
    line = batch.lines.get(entry=entries[0])
    before = patient_balance_pt(owner, patient_id)
    r = answer(world, line, status="short", paid="1500.00", reason="الشركة حسبت أقل")
    assert r.status_code == 200, r.json()

    line.refresh_from_db()
    owed = line.amount_pt - line.settled_pt
    assert owed > 0
    data = read_batch(world, batch)
    assert data["shortfall"] == f"{owed // 100}.{owed % 100:02d}"
    assert data["lines"][0]["shortfall"] == data["shortfall"]
    # the figure on the screen is the money that actually landed on the patient's bill
    assert patient_balance_pt(owner, patient_id) - before == owed


def test_a_line_waiting_on_the_company_is_not_short(world, priced_type, reviewer):
    entries, batch, patient_id, owner = build(world, reviewer, priced_type)
    assert batch.status == ClaimBatchStatus.SUBMITTED
    data = read_batch(world, batch)
    assert data["shortfall"] == "0.00"
    assert [line["shortfall"] for line in data["lines"]] == ["0.00"]
    assert batch.lines.get().status == ClaimLineStatus.UNSETTLED


def test_the_batch_shortfall_is_the_sum_of_its_answered_lines(world, priced_type, reviewer):
    entries, batch, patient_id, owner = build(world, reviewer, priced_type, teeth=("16", "26"))
    short_line = batch.lines.get(entry=entries[0])
    paid_line = batch.lines.get(entry=entries[1])
    short = answer(world, short_line, status="short", paid="1500.00", reason="حسبت أقل")
    assert short.status_code == 200, short.json()
    assert answer(world, paid_line, status="paid").status_code == 200

    short_line.refresh_from_db()
    owed = short_line.amount_pt - short_line.settled_pt
    expected = f"{owed // 100}.{owed % 100:02d}"
    data = read_batch(world, batch)
    assert data["shortfall"] == expected
    assert [line["shortfall"] for line in data["lines"]] == [expected, "0.00"]
    # once every line is answered the header is the claim minus the payment, because both are the
    # sum of the same lines
    batch.refresh_from_db()
    claim = sum(line.amount_pt for line in batch.lines.all())
    paid = sum(line.settled_pt for line in batch.lines.all())
    assert (batch.claimed_pt, batch.paid_pt) == (claim, paid)
    assert (claim - paid) == owed
    assert data["shortfall"] == f"{(claim - paid) // 100}.{(claim - paid) % 100:02d}"


def test_a_half_answered_batch_shows_what_its_answered_lines_left(world, priced_type, reviewer):
    """A header that contradicted the line under it would be the thing reception stops trusting."""
    entries, batch, patient_id, owner = build(world, reviewer, priced_type, teeth=("16", "26"))
    short_line = batch.lines.get(entry=entries[0])
    waiting = batch.lines.get(entry=entries[1])
    answered = answer(world, short_line, status="short", paid="1500.00", reason="حسبت أقل")
    assert answered.status_code == 200, answered.json()

    short_line.refresh_from_db()
    owed = short_line.amount_pt - short_line.settled_pt
    assert owed > 0
    data = read_batch(world, batch)
    assert waiting.status == ClaimLineStatus.UNSETTLED
    assert data["shortfall"] == f"{owed // 100}.{owed % 100:02d}"
    assert [line["shortfall"] for line in data["lines"]] == [
        f"{owed // 100}.{owed % 100:02d}",
        "0.00",
    ]


@pytest.mark.parametrize(
    ("short_by_pt", "expected_status"),
    ((100, ClaimBatchStatus.PARTIAL), (None, ClaimBatchStatus.LATE)),
)
def test_a_hand_typed_settlement_leaves_money_no_line_carries(
    world, priced_type, reviewer, short_by_pt, expected_status
):
    """The hole this leaves: a payment typed on the batch instead of answered line by line.

    Nothing moves to the patient, no line carries the difference, and the header cannot show it
    either, because the header is the sum of the lines. A whole claim answered with nothing is the
    same hole at full size: the clinic absorbs every pound of it. Recorded as it stands, so the
    allocation question is answered on evidence.
    """
    entries, batch, patient_id, owner = build(world, reviewer, priced_type, teeth=("16", "26"))
    claim = batch.claimed_pt
    assert claim > 0
    before = patient_balance_pt(owner, patient_id)
    typed = 0 if short_by_pt is None else claim - short_by_pt
    settled = claim_service.settle_batch(
        user=owner, batch_id=batch.pk, paid_pt=typed, notes="دفعة بالجملة"
    )
    assert settled.status == expected_status
    batch.refresh_from_db()

    data = read_batch(world, batch)
    assert data["shortfall"] == "0.00"
    assert [row["shortfall"] for row in data["lines"]] == ["0.00", "0.00"]
    assert not EntryAdjustment.objects.filter(entry__in=entries).exists()
    assert patient_balance_pt(owner, patient_id) == before
    # the money the claim asked for and nobody paid, which no figure on the screen carries
    assert claim - batch.paid_pt == (claim if short_by_pt is None else short_by_pt)


def build_for(world, reviewer, priced_type, coverage: str, teeth=("16",)):
    """A second company's own batch, so the list has more than one row to pay queries for."""
    company, patient_id = company_patient(world, coverage=coverage)
    for tooth in teeth:
        completed_entry(world, reviewer, priced_type, patient_id, tooth=tooth, status="approved")
    owner = world["users"]["owner"]
    batch = claim_service.open_batch(user=owner, company_id=company.pk, month=month_start())
    claim_service.submit_batch(user=owner, batch_id=batch.pk)
    batch.refresh_from_db()
    for line in batch.lines.all():
        answer(world, line, status="short", paid="1500.00", reason="حسبت أقل")
    return batch


def list_queries(world) -> int:
    with CaptureQueriesContext(connection) as caught:
        response = world["c"]["owner"].get("/api/v1/claims/")
        assert response.status_code == 200, response.json()
        assert len(response.json()) >= 1
    return len(caught)


def test_the_batch_list_does_not_query_its_lines_once_per_row(world, priced_type, reviewer):
    """A one-row list hides this, so the count is taken before and after the rows arrive."""
    build_for(world, reviewer, priced_type, "100.00")
    one_row = list_queries(world)
    build_for(world, reviewer, priced_type, "90.00")
    build_for(world, reviewer, priced_type, "80.00")
    assert len(world["c"]["owner"].get("/api/v1/claims/").json()) == 3
    assert list_queries(world) == one_row
