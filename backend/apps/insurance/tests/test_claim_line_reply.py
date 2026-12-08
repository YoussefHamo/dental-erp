"""The payer answers the claim line by line (Youssef, 7 Dec: point 11 of the model).

Paid, paid less, or rejected with a reason - per line, not one monthly figure. What a line does not
pay moves to the patient there and then, exactly once.
"""

# ruff: noqa: F811  (fixtures reused from test_approvals are also test arguments)

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.billing.selectors import patient_balance_pt
from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.core.errors import InvariantViolation
from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import (
    ClaimBatch,
    ClaimBatchStatus,
    ClaimLineStatus,
    EntryAdjustment,
)
from apps.insurance.services import claims as claim_service
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    priced_type,
    reviewer,
    world,
)
from apps.insurance.tests.test_claims import (  # noqa: F401  (reused helpers)
    company_patient,
    completed_entry,
    decide,
    late_ask,
    month_start,
)

pytestmark = pytest.mark.django_db


def build(world, reviewer, priced_type, tooth="16", **answer):
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, tooth=tooth, **answer)
    owner = world["users"]["owner"]
    batch = claim_service.open_batch(user=owner, company_id=company.pk, month=month_start())
    claim_service.submit_batch(user=owner, batch_id=batch.pk)
    line = batch.lines.get(entry=entry)
    return entry, batch, line, patient_id, owner


def answer(world, line, **body):
    return world["c"]["owner"].post(f"/api/v1/claims/lines/{line.pk}/settle/", body, format="json")


def test_a_paid_line_asks_the_patient_for_nothing(world, priced_type, reviewer):
    entry, batch, line, patient_id, owner = build(world, reviewer, priced_type, status="approved")
    before = patient_balance_pt(owner, patient_id)
    r = answer(world, line, status="paid")
    assert r.status_code == 200, r.json()
    line.refresh_from_db()
    assert (line.status, line.settled_pt) == (ClaimLineStatus.PAID, line.amount_pt)
    assert not EntryAdjustment.objects.filter(entry=entry).exists()
    assert patient_balance_pt(owner, patient_id) == before
    batch.refresh_from_db()
    assert (batch.status, batch.paid_pt) == (ClaimBatchStatus.PAID, batch.claimed_pt)


def test_a_short_line_moves_the_difference_to_the_patient(world, priced_type, reviewer):
    entry, batch, line, patient_id, owner = build(world, reviewer, priced_type, status="approved")
    before = patient_balance_pt(owner, patient_id)
    r = answer(world, line, status="short", paid="1500.00", reason="الشركة حسبت أقل")
    assert r.status_code == 200, r.json()
    line.refresh_from_db()
    assert (line.status, line.settled_pt) == (ClaimLineStatus.SHORT, 150_000)
    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.company_share_delta_pt, row.patient_share_delta_pt) == (-100_000, 100_000)
    assert row.claim_line_id == line.pk
    assert patient_balance_pt(owner, patient_id) == before + 100_000
    batch.refresh_from_db()
    assert (batch.status, batch.paid_pt) == (ClaimBatchStatus.PARTIAL, 150_000)


def test_a_rejected_line_moves_the_whole_share_to_the_patient(world, priced_type, reviewer):
    entry, batch, line, patient_id, owner = build(world, reviewer, priced_type, status="approved")
    before = patient_balance_pt(owner, patient_id)
    r = answer(world, line, status="rejected", reason="مش مغطى")
    assert r.status_code == 200, r.json()
    line.refresh_from_db()
    assert (line.status, line.settled_pt) == (ClaimLineStatus.REJECTED, 0)
    row = EntryAdjustment.objects.get(entry=entry)
    assert row.patient_share_delta_pt == line.amount_pt
    assert patient_balance_pt(owner, patient_id) == before + line.amount_pt
    batch.refresh_from_db()
    assert (batch.status, batch.paid_pt) == (ClaimBatchStatus.LATE, 0)


def test_a_shortfall_or_a_rejection_needs_a_reason(world, priced_type, reviewer):
    _, _, line, _, _ = build(world, reviewer, priced_type, status="approved")
    for body in ({"status": "short", "paid": "1500.00"}, {"status": "rejected"}):
        r = answer(world, line, **body)
        assert r.status_code == 400, r.json()
        assert r.json()["error"]["code"] == "line_reason_required"


def test_a_line_cannot_be_answered_before_the_batch_is_sent(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    line = batch.lines.get(entry=entry)
    r = answer(world, line, status="paid")
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "claim_batch_open"


def test_a_line_is_answered_once(world, priced_type, reviewer):
    _, _, line, _, _ = build(world, reviewer, priced_type, status="approved")
    assert answer(world, line, status="paid").status_code == 200
    again = answer(world, line, status="rejected", reason="مش مغطى")
    assert again.status_code == 409, again.json()
    assert again.json()["error"]["code"] == "claim_line_answered"


def test_answering_a_line_and_reconciling_the_batch_charges_the_patient_once(
    world, priced_type, reviewer
):
    """The one thing that must be impossible: the same line moving money twice."""
    entry, batch, line, patient_id, owner = build(world, reviewer, priced_type, status="approved")
    before = patient_balance_pt(owner, patient_id)
    assert answer(world, line, status="short", paid="1000.00", reason="نقص").status_code == 200
    moved = patient_balance_pt(owner, patient_id) - before
    assert moved == 150_000

    # The month closes on the lines: a total that is not their sum is refused, so the one route
    # that could have moved money twice stays closed (Youssef, 09:30, 8 Dec).
    with pytest.raises(InvariantViolation) as err:
        claim_service.settle_batch(user=owner, batch_id=batch.pk, paid_pt=250_000)
    assert err.value.code == "claim_lines_do_not_add_up"
    assert EntryAdjustment.objects.filter(entry=entry).count() == 1
    assert patient_balance_pt(owner, patient_id) == before + 150_000

    # And the database itself refuses a second adjustment row for the same line.
    with pytest.raises(IntegrityError), transaction.atomic():
        EntryAdjustment.objects.create(
            entry=entry,
            claim_line=line,
            company_share_delta_pt=-150_000,
            patient_share_delta_pt=150_000,
            created_by=owner,
            updated_by=owner,
        )


def test_reception_cannot_answer_a_line(world, priced_type, reviewer):
    _, _, line, _, _ = build(world, reviewer, priced_type, status="approved")
    r = world["c"]["reception"].post(
        f"/api/v1/claims/lines/{line.pk}/settle/", {"status": "paid"}, format="json"
    )
    assert r.status_code == 403, r.json()


def test_another_branch_cannot_answer_the_line(world, priced_type, reviewer, make_user):
    _, _, line, _, _ = build(world, reviewer, priced_type, status="approved")
    other = logged_in_client(make_user("accountant", ["SM"]))
    r = other.post(f"/api/v1/claims/lines/{line.pk}/settle/", {"status": "paid"}, format="json")
    assert r.status_code == 404, r.json()


def test_nobody_signed_in_cannot_answer_the_line(world, priced_type, reviewer):
    _, _, line, _, _ = build(world, reviewer, priced_type, status="approved")
    r = APIClient().post(
        f"/api/v1/claims/lines/{line.pk}/settle/", {"status": "paid"}, format="json"
    )
    assert r.status_code == 401, r.json()


def test_the_batch_total_is_checked_against_the_lines_not_typed_over_them(
    world, priced_type, reviewer
):
    _, batch, line, _, _ = build(world, reviewer, priced_type, status="approved")
    assert (
        answer(world, line, status="short", paid="1000.00", reason="الشركة دفعت أقل").status_code
        == 200
    )
    with pytest.raises(InvariantViolation) as err:
        claim_service.settle_batch(
            user=world["users"]["owner"], batch_id=batch.pk, paid_pt=100_001
        )
    assert err.value.code == "claim_lines_do_not_add_up"


def test_the_figure_the_lines_set_is_audited(world, priced_type, reviewer):
    _, batch, line, _, _ = build(world, reviewer, priced_type, status="approved")
    assert answer(world, line, status="paid").status_code == 200
    batch.refresh_from_db()
    rows = AuditLog.objects.filter(object_type="claim_batch", object_id=batch.pk, action="update")
    reconciled = [row for row in rows if row.after and row.after.get("paid_pt") == batch.claimed_pt]
    assert reconciled, [row.after for row in rows]
    assert reconciled[0].before["paid_pt"] == 0
    assert reconciled[0].before["status"] == ClaimBatchStatus.SUBMITTED


def test_an_answer_on_a_settled_batch_is_refused(world, priced_type, reviewer):
    """A month the code cannot leave half-answered still refuses the answer, built by hand.

    The batch closes only once every line carries its figure, so a settled month with a waiting
    line cannot be made by the code any more. The guard stays, and this is the state it guards.
    """
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, tooth="16", status="approved")
    completed_entry(world, reviewer, priced_type, patient_id, tooth="26", status="approved")
    owner = world["users"]["owner"]
    batch = claim_service.open_batch(user=owner, company_id=company.pk, month=month_start())
    claim_service.submit_batch(user=owner, batch_id=batch.pk)
    first, waiting = list(batch.lines.order_by("pk"))
    assert answer(world, first, status="paid").status_code == 200
    ClaimBatch.objects.filter(pk=batch.pk).update(status=ClaimBatchStatus.PAID)
    with pytest.raises(InvariantViolation) as err:
        claim_service.settle_line(user=owner, line_id=waiting.pk, status="paid")
    assert err.value.code == "claim_batch_settled"


def test_undoing_the_procedure_after_an_answer_takes_the_settlement_back(
    world, priced_type, reviewer
):
    entry, batch, line, _, _ = build(world, reviewer, priced_type, status="approved")
    assert (
        answer(world, line, status="short", paid="1000.00", reason="الشركة دفعت أقل").status_code
        == 200
    )
    r = world["c"]["owner"].post(
        f"/api/v1/chart/entries/{entry.pk}/undo/", {"reason": "السن الغلط"}, format="json"
    )
    assert r.status_code == 201, r.json()
    line.refresh_from_db()
    batch.refresh_from_db()
    assert (line.amount_pt, line.settled_pt, line.status) == (0, 0, ClaimLineStatus.UNSETTLED)
    assert (batch.claimed_pt, batch.paid_pt) == (0, 0)
    live = EntryAdjustment.objects.filter(entry=entry, is_deleted=False)
    assert sum(row.company_share_delta_pt for row in live) == 0
    assert sum(row.patient_share_delta_pt for row in live) == 0
    audited = [
        row
        for row in AuditLog.objects.filter(
            object_type="claim_line", object_id=line.pk, action="update"
        )
        if row.before
    ]
    assert [row.before["settled_pt"] for row in audited] == [100_000]


def _bill(world, entry):
    """The bill the completion already made for this procedure (one invoice per completion)."""
    from apps.billing.tests.helpers import open_shift

    open_shift(world)
    entry.refresh_from_db()
    assert entry.invoice_line_id is not None
    return entry.invoice_line.invoice_id


def _undo(world, entry, reason="السن الغلط"):
    return world["c"]["owner"].post(
        f"/api/v1/chart/entries/{entry.pk}/undo/", {"reason": reason}, format="json"
    )


def test_the_charge_an_answer_added_leaves_the_patients_bill_on_the_undo(
    world, priced_type, reviewer
):
    """A patient is never left holding a bill for work that came off the chart."""
    from apps.billing.models import InvoiceLine

    entry, batch, line_row, patient_id, owner = build(
        world, reviewer, priced_type, status="partial", approved_percent="60.00"
    )
    _bill(world, entry)
    before = patient_balance_pt(owner, patient_id)

    moved = answer(world, line_row, status="short", paid="1000.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()
    line_row.refresh_from_db()
    charge = line_row.charge_invoice_line
    assert charge is not None and charge.total_pt == 50_000
    assert patient_balance_pt(owner, patient_id) == before + 50_000

    r = _undo(world, entry)
    assert r.status_code == 201, r.json()
    line_row.refresh_from_db()
    assert line_row.charge_invoice_line_id is None
    # The procedure itself came off the chart as well, so the patient owes nothing for it any
    # more: what this proves is that the answer's 50_000 is not left behind on top of that.
    assert patient_balance_pt(owner, patient_id) == 0
    # The charge sat on an issued bill, so it is corrected by a reversal line beside it.
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1
    reversed_bill = AuditLog.objects.filter(
        action="invoice.charge_reversed", object_id=charge.invoice_id
    )
    assert reversed_bill.exists()


def test_the_undo_corrects_the_procedures_line_and_the_answers_charge_each_once(
    world, priced_type, reviewer
):
    """Two corrections, two rows, and never the same row corrected twice."""
    from apps.billing.models import Invoice, InvoiceLine

    entry, batch, line_row, patient_id, owner = build(
        world, reviewer, priced_type, status="partial", approved_percent="60.00"
    )
    invoice_id = _bill(world, entry)

    moved = answer(world, line_row, status="short", paid="1000.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()
    line_row.refresh_from_db()
    charge = line_row.charge_invoice_line
    assert charge is not None
    charge_bill = charge.invoice_id
    assert charge_bill != invoice_id  # the first bill was issued, so the charge got its own

    r = _undo(world, entry)
    assert r.status_code == 201, r.json()
    assert Invoice.objects.get(pk=charge_bill).total_pt == 0
    assert Invoice.objects.get(pk=invoice_id).total_pt == 0
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1
    procedure_line = InvoiceLine.all_objects.get(pk=entry.undo_requests.last().invoice_line_id)
    assert InvoiceLine.all_objects.filter(reversal_of=procedure_line, is_deleted=False).count() == 1


def test_the_same_charge_is_never_reversed_twice(world, priced_type, reviewer):
    from apps.billing.models import InvoiceLine
    from apps.billing.services.completed import reverse_moved_charge

    entry, batch, line_row, patient_id, owner = build(
        world, reviewer, priced_type, status="partial", approved_percent="60.00"
    )
    _bill(world, entry)
    moved = answer(world, line_row, status="short", paid="1000.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()
    line_row.refresh_from_db()
    charge = line_row.charge_invoice_line
    reverse_moved_charge(charge, reason="تراجع", actor=owner)
    reverse_moved_charge(charge, reason="تراجع", actor=owner)
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1


def build_with_late_drop(world, reviewer, priced_type):
    """A partial decision after completion, then the month's claim, then the payer's answer."""
    company, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    dropped = decide(
        reviewer, late_ask(world, entry), status="partial", approved_percent="40.00", reason="تعديل"
    )
    assert dropped.status_code == 200, dropped.json()
    owner = world["users"]["owner"]
    batch = claim_service.open_batch(user=owner, company_id=company.pk, month=month_start())
    claim_service.submit_batch(user=owner, batch_id=batch.pk)
    return entry, batch, batch.lines.get(entry=entry), patient_id, owner


def test_a_paid_charge_is_not_reversed_without_a_drawer(world, priced_type, reviewer):
    """The person undoing hears one clear refusal before anything is written, not a 500."""
    from apps.billing.models import Invoice, InvoiceLine
    from apps.billing.tests.helpers import open_shift, pay

    entry, batch, line_row, patient_id, owner = build(
        world, reviewer, priced_type, status="partial", approved_percent="60.00"
    )
    shift = open_shift(world)
    moved = answer(world, line_row, status="short", paid="1000.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()
    line_row.refresh_from_db()
    charge = line_row.charge_invoice_line
    assert charge is not None

    charge_bill = Invoice.objects.get(pk=charge.invoice_id)
    cash = f"{charge_bill.total_pt // 100}.{charge_bill.total_pt % 100:02d}"
    paid = pay(world, charge_bill.pk, charge_bill.total_pt)
    assert paid.status_code == 201, paid.json()
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{shift['id']}/close/", {"counted_cash": cash}, format="json"
    )
    assert closed.status_code == 200, closed.json()

    r = _undo(world, entry)
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "no_open_shift"
    # Nothing was written: the charge still stands and the line still carries its answer.
    line_row.refresh_from_db()
    assert line_row.charge_invoice_line_id == charge.pk
    assert line_row.settled_pt == 100_000
    assert not InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).exists()


def test_the_undo_leaves_the_late_decision_standing_to_the_piaster(world, priced_type, reviewer):
    """A late decision on the same procedure is somebody else's money: it is cancelled once."""
    entry, batch, line_row, patient_id, owner = build_with_late_drop(world, reviewer, priced_type)
    moved = answer(world, line_row, status="short", paid="600.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()

    r = _undo(world, entry)
    assert r.status_code == 201, r.json()
    live = EntryAdjustment.objects.filter(entry=entry, is_deleted=False)
    assert sum(row.patient_share_delta_pt for row in live) == 0
    assert sum(row.company_share_delta_pt for row in live) == 0
    # The late drop, the answer, and exactly one row cancelling both - never a mirror per row.
    assert live.count() == 3
    # To the piaster: the ledger is back to zero and so is the bill, including the charge the late
    # decision itself had put on it (the approvals slice, decision of 8 Dec).
    assert patient_balance_pt(owner, patient_id) == 0


def test_reversing_the_answer_alone_leaves_the_late_decision_in_place(world, priced_type, reviewer):
    """The claim's own row comes back; a late decision the chart has not cancelled stays."""
    from apps.insurance.services.claims import _reverse_answered_line

    entry, batch, line_row, patient_id, owner = build_with_late_drop(world, reviewer, priced_type)
    moved = answer(world, line_row, status="short", paid="600.00", reason="الشركة دفعت أقل")
    assert moved.status_code == 200, moved.json()

    _reverse_answered_line(line_row, owner)
    live = EntryAdjustment.objects.filter(entry=entry, is_deleted=False)
    assert sum(row.patient_share_delta_pt for row in live) == 50_000
    assert sum(row.company_share_delta_pt for row in live) == -50_000
