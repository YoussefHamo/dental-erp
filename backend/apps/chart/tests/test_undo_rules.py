"""The un-complete's two refusals, and what it leaves behind (Youssef, 7 Dec).

The company reviewer finishes a procedure and takes one back in one step. Two things still stop
him: a completion older than two calendar months, and a line the payer has already been asked for.
Both are the owner's. A line on a month's batch that is still open follows the reversal, and the
approval that priced the procedure is stamped and leaves the report.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone

from apps.billing.tests.helpers import code_of
from apps.chart import services as chart_services
from apps.chart.models import ProcedureStatus, ToothEntry, UndoRequest
from apps.insurance.models import (
    ApprovalRequest,
    ClaimBatch,
    ClaimBatchStatus,
    ClaimLine,
    Company,
    EntryAdjustment,
)
from apps.insurance.selectors import approvals_for_user
from apps.insurance.services.claims import sync_line
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 731 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="كريم عادل", phone_raw=next(_phones))
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


@pytest.fixture
def completed(world, patient, priced_type):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": priced_type.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return ToothEntry.objects.get(pk=r.json()["id"])


def ask(client, entry, reason="السن الغلط"):
    return client.post(f"/api/v1/chart/entries/{entry.pk}/undo/", {"reason": reason}, format="json")


def _company():
    return Company.objects.create(name="شركة النيل للتأمين الطبي", payer_kind="insurance")


def test_a_completion_older_than_two_months_is_the_owners(world, completed):
    ToothEntry.objects.filter(pk=completed.pk).update(
        completed_at=timezone.now() - timedelta(days=70)
    )
    completed.refresh_from_db()
    r = ask(world["c"]["auditor"], completed)
    assert r.status_code == 409 and code_of(r) == "undo_too_old", r.json()
    # The owner makes that correction, in one step, the same way.
    assert ask(world["c"]["owner"], completed).status_code == 201


def test_a_completion_inside_two_months_goes_through(world, completed):
    ToothEntry.objects.filter(pk=completed.pk).update(
        completed_at=timezone.now() - timedelta(days=40)
    )
    completed.refresh_from_db()
    r = ask(world["c"]["auditor"], completed)
    assert r.status_code == 201, r.json()
    assert r.json()["status"] == "approved"


def test_a_line_on_a_sent_claim_is_the_owners(world, completed):
    batch = ClaimBatch.objects.create(
        company=_company(), month=date(2026, 12, 1), status=ClaimBatchStatus.SUBMITTED
    )
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=0)
    r = ask(world["c"]["auditor"], completed)
    assert r.status_code == 409 and code_of(r) == "entry_on_sent_claim", r.json()
    assert ask(world["c"]["owner"], completed).status_code == 201


def test_an_open_months_line_follows_the_reversal(world, completed):
    batch = ClaimBatch.objects.create(company=_company(), month=date(2026, 12, 1))
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=0)
    r = ask(world["c"]["auditor"], completed)
    assert r.status_code == 201, r.json()
    # The line owed nothing once the procedure came off, so it is dropped from the open month.
    assert not ClaimLine.objects.filter(entry=completed).exists()


def test_the_reviewer_takes_back_a_company_share_in_one_step(world, completed):
    ToothEntry.objects.filter(pk=completed.pk).update(company_share_pt=12_000)
    completed.refresh_from_db()
    # The doctor's undo stops on a company share (rule 37); the reviewer's does not, because he
    # owns the company's money side (approvals.decide).
    stopped = ask(world["c"]["doctor"], completed)
    assert stopped.status_code == 409 and code_of(stopped) == "entry_company_share"
    r = ask(world["c"]["auditor"], completed)
    assert r.status_code == 201, r.json()
    assert r.json()["status"] == "approved"
    completed.refresh_from_db()
    assert completed.status == ProcedureStatus.PLANNED
    assert completed.company_share_pt == 0


def test_the_request_door_says_the_undo_is_the_company_reviewers_approval(world, completed):
    """The request door refuses in its own words (reviewer, 8 Dec).

    The direct-door line tells the reader to file an undo request. On the request door that is the
    sentence they just acted on, and no request is written there at all, so the refusal says where
    the undo does happen: the company reviewer's approval, on the companies screen.
    """
    ToothEntry.objects.filter(pk=completed.pk).update(company_share_pt=12_000)
    completed.refresh_from_db()
    r = ask(world["c"]["doctor"], completed)
    assert r.status_code == 409 and code_of(r) == "entry_company_share"
    line = r.json()["error"]["message"]
    assert "مراجع الشركات" in line and "شاشة الشركات" in line
    assert "ابعت طلب تراجع" not in line
    assert "بيستنى" not in line
    assert not UndoRequest.objects.filter(entry=completed).exists()
    # The direct door still names the request, because there the request is the route that works.
    direct = world["c"]["doctor"].patch(
        f"/api/v1/chart/entries/{completed.pk}/",
        {"status": "planned", "reason": "السن الغلط"},
        format="json",
    )
    assert direct.status_code == 409 and code_of(direct) == "entry_company_share"
    assert "ابعت طلب تراجع" in direct.json()["error"]["message"]


def test_the_reversal_takes_the_approval_out_of_the_report(world, completed):
    row = ApprovalRequest.objects.create(
        patient_id=completed.patient_id,
        entry=completed,
        company=_company(),
        requested_amount_pt=150_000,
    )
    assert ask(world["c"]["auditor"], completed).status_code == 201
    row.refresh_from_db()
    assert row.reversed_at is not None and row.reversed_by_id is not None
    assert not approvals_for_user(world["users"]["auditor"]).filter(pk=row.pk).exists()


def test_the_request_side_refuses_too_old_before_a_row_is_written(world, completed):
    """A doctor holds no chart.undo_direct, so only the request-side check can refuse him."""
    ToothEntry.objects.filter(pk=completed.pk).update(
        completed_at=timezone.now() - timedelta(days=70)
    )
    completed.refresh_from_db()
    r = ask(world["c"]["doctor"], completed)
    assert r.status_code == 409 and code_of(r) == "undo_too_old", r.json()
    assert not UndoRequest.objects.filter(entry=completed).exists()


def test_the_request_side_refuses_a_sent_claim_before_a_row_is_written(world, completed):
    batch = ClaimBatch.objects.create(
        company=_company(), month=date(2026, 12, 1), status=ClaimBatchStatus.SUBMITTED
    )
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=0)
    r = ask(world["c"]["doctor"], completed)
    assert r.status_code == 409 and code_of(r) == "entry_on_sent_claim", r.json()
    assert not UndoRequest.objects.filter(entry=completed).exists()


def test_exactly_two_months_is_still_allowed_and_a_day_more_is_not(world, completed, monkeypatch):
    """The line the owner drew is the calendar date, so the boundary is tested on the date."""
    monkeypatch.setattr(chart_services, "today_cairo", lambda: date(2026, 12, 7))
    ToothEntry.objects.filter(pk=completed.pk).update(
        completed_at=timezone.make_aware(datetime(2026, 10, 7, 10, 0))
    )
    completed.refresh_from_db()
    assert ask(world["c"]["auditor"], completed).status_code == 201
    # One day further back is past the line.
    entry2 = completed
    ToothEntry.objects.filter(pk=entry2.pk).update(
        status=ProcedureStatus.COMPLETED,
        completed_at=timezone.make_aware(datetime(2026, 10, 6, 10, 0)),
    )
    entry2.refresh_from_db()
    r = ask(world["c"]["auditor"], entry2)
    assert r.status_code == 409 and code_of(r) == "undo_too_old", r.json()


def test_an_adjustment_row_does_not_leave_the_company_money_on_the_open_claim(world, completed):
    """The reviewer's own state: completed, one adjustment, an open December line at 5000."""
    batch = ClaimBatch.objects.create(company=_company(), month=date(2026, 12, 1))
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=5_000)
    EntryAdjustment.objects.create(
        entry=completed,
        company_share_delta_pt=5_000,
        patient_share_delta_pt=-5_000,
        reason="قرار متأخر",
    )
    assert ask(world["c"]["auditor"], completed).status_code == 201
    completed.refresh_from_db()
    assert completed.status == ProcedureStatus.PLANNED
    # The line the company would be asked to pay is gone, and the patient owes nothing for it.
    assert not ClaimLine.objects.filter(entry=completed).exists()
    assert completed.patient_share_pt == 0 and completed.company_share_pt == 0
    # The ledger keeps both rows and the sums come back to zero.
    rows = EntryAdjustment.objects.filter(entry=completed)
    assert sum(r.company_share_delta_pt for r in rows) == 0
    assert sum(r.patient_share_delta_pt for r in rows) == 0


def test_sync_line_reads_a_procedure_that_is_no_longer_done_as_zero(world, completed):
    batch = ClaimBatch.objects.create(company=_company(), month=date(2026, 12, 1))
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=5_000)
    ToothEntry.objects.filter(pk=completed.pk).update(
        company_share_pt=5_000, status=ProcedureStatus.PLANNED
    )
    completed.refresh_from_db()
    sync_line(entry=completed)
    assert not ClaimLine.objects.filter(entry=completed).exists()


def test_an_owners_reversal_after_the_claim_went_out_is_marked(world, completed):
    company = _company()
    row = ApprovalRequest.objects.create(
        patient_id=completed.patient_id,
        entry=completed,
        company=company,
        requested_amount_pt=150_000,
    )
    batch = ClaimBatch.objects.create(
        company=company, month=date(2026, 12, 1), status=ClaimBatchStatus.SUBMITTED
    )
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=0)
    assert ask(world["c"]["owner"], completed).status_code == 201
    row.refresh_from_db()
    assert row.reversed_at is not None and row.reversed_after_sent is True
    # The paper shows it instead of the chart quietly disagreeing with it.
    assert approvals_for_user(world["users"]["owner"]).filter(pk=row.pk).exists()


def test_a_reversed_approval_cannot_be_answered(world, completed):
    """The report keeps a reversed-after-sent row, and that row is still not answerable."""
    company = _company()
    row = ApprovalRequest.objects.create(
        patient_id=completed.patient_id,
        entry=completed,
        company=company,
        requested_amount_pt=150_000,
    )
    batch = ClaimBatch.objects.create(
        company=company, month=date(2026, 12, 1), status=ClaimBatchStatus.SUBMITTED
    )
    ClaimLine.objects.create(batch=batch, entry=completed, amount_pt=0)
    assert ask(world["c"]["owner"], completed).status_code == 201
    row.refresh_from_db()
    assert row.reversed_after_sent is True
    assert approvals_for_user(world["users"]["owner"]).filter(pk=row.pk).exists()
    r = world["c"]["auditor"].post(
        f"/api/v1/approvals/{row.pk}/decide/", {"status": "approved"}, format="json"
    )
    assert r.status_code == 404, r.json()
    row.refresh_from_db()
    assert row.status == "requested" and row.decided_by_id is None


def test_a_second_reversal_cancels_the_net_and_writes_nothing(world, completed):
    """Done, taken back, done again and taken back again: still two rows and a net of zero."""
    EntryAdjustment.objects.create(
        entry=completed,
        company_share_delta_pt=5_000,
        patient_share_delta_pt=-5_000,
        reason="قرار متأخر",
    )
    assert ask(world["c"]["auditor"], completed).status_code == 201
    rows_after_first = EntryAdjustment.objects.filter(entry=completed).count()
    assert rows_after_first == 2
    ToothEntry.objects.filter(pk=completed.pk).update(
        status=ProcedureStatus.COMPLETED,
        completed_at=timezone.now(),
        company_share_pt=5_000,
    )
    completed.refresh_from_db()
    assert ask(world["c"]["auditor"], completed).status_code == 201
    rows = EntryAdjustment.objects.filter(entry=completed)
    assert rows.count() == rows_after_first
    assert sum(r.company_share_delta_pt for r in rows) == 0
    assert sum(r.patient_share_delta_pt for r in rows) == 0
    completed.refresh_from_db()
    assert completed.company_share_pt == 0 and completed.patient_share_pt == 0
