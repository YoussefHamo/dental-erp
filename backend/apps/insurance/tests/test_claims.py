"""The late decision and the month's claim batch (spec 04, MONEY-RULES 35-36).

A company that answers after the procedure is completed moves the money in a row beside the
freeze, never inside it. The only way in is a second ask: the freeze refuses to complete a
procedure whose request is still open (rule 35), so a late answer arrives on a re-ask. The month's
batch carries the company share of the decided procedures and tracks how the company settled it.
"""

# ruff: noqa: F811  (fixtures reused from test_approvals are also test arguments)

from __future__ import annotations

from datetime import date

import pytest
from django.utils import timezone

from apps.billing.models import (
    AdvanceUse,
    Invoice,
    InvoiceStatus,
    RefundRequest,
    RefundStatus,
)
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.advances import advance_remaining_pt, take_advance
from apps.billing.services.completed import create_draft_from_entries, patient_share_pt
from apps.billing.services.invoices import MIN_REASON
from apps.billing.services.shifts import open_shift
from apps.billing.services.statement import patient_statement
from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.billing.tests.helpers import approve_refund
from apps.chart.services import record_entry, set_entry_status
from apps.core.models import AuditAction, AuditLog
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import (
    ApprovalRequest,
    ClaimBatch,
    ClaimBatchStatus,
    ClaimLine,
    EntryAdjustment,
)
from apps.insurance.services import claims as claim_service
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    ask,
    company_patient,
    decide,
    priced_type,
    reviewer,
    world,
)
from apps.patients.models import Patient

pytestmark = pytest.mark.django_db


def planned_on(world, priced_type, patient_id, tooth="16"):
    return record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth=tooth,
        procedure_type_id=priced_type.pk,
        status="planned",
    )


def asked_again(world, entry, reason="طلب تاني من الشركة"):
    """A second ask on the same procedure; it carries the reason rule 35 asks for."""
    return world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/", {"reason": reason}, format="json"
    )


def completed_entry(world, reviewer, priced_type, patient_id, tooth="16", **answer):
    """Planned, asked, answered and completed: the freeze is in place and nothing is pending."""
    entry = planned_on(world, priced_type, patient_id, tooth)
    request_id = ask(world, entry).json()["id"]
    decided = decide(reviewer, request_id, **answer)
    assert decided.status_code == 200, decided.json()
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    return entry


def late_ask(world, entry):
    made = asked_again(world, entry)
    assert made.status_code == 201, made.json()
    return made.json()["id"]


def month_start() -> date:
    return timezone.localdate().replace(day=1)


def test_a_decision_after_completion_moves_the_money_beside_the_freeze(
    world, priced_type, reviewer
):
    """The freeze stays the only place the amounts are written; the decision lands next to it."""
    _, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        250_000,
        250_000,
        0,
    )
    r = decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    assert (entry.company_share_pt, entry.patient_share_pt) == (250_000, 0)  # untouched
    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.company_share_delta_pt, row.patient_share_delta_pt) == (-250_000, 250_000)
    assert row.reason == "غير مغطى"
    assert ApprovalRequest.objects.filter(entry=entry, status="rejected").count() == 1


def test_the_balance_and_the_invoice_read_the_adjustment(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    owner = world["users"]["owner"]
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    before = patient_balance_pt(owner, patient_id)
    decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    entry.refresh_from_db()
    assert patient_share_pt(entry) == 250_000  # what the invoice line carries
    assert patient_balance_pt(owner, patient_id) == before + 250_000


def test_a_partial_decision_after_completion_keeps_the_approved_part(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    r = decide(
        reviewer, late_ask(world, entry), status="partial", approved_percent="60.00", reason="جزئي"
    )
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    row = EntryAdjustment.objects.get(entry=entry)
    assert row.company_share_delta_pt == 150_000 - 250_000
    assert patient_share_pt(entry) == 100_000
    assert ApprovalRequest.objects.filter(entry=entry, status="partial").count() == 1


def test_the_batch_collects_the_decided_procedures_of_the_month(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    approved = completed_entry(world, reviewer, priced_type, patient_id, "16", status="approved")
    partial = completed_entry(
        world, reviewer, priced_type, patient_id, "17", status="partial", approved_percent="60.00"
    )
    completed_entry(
        world, reviewer, priced_type, patient_id, "18", status="rejected", reason="مش مغطى"
    )
    # Nobody asked the company about this one, so it is not a claim.
    unasked = planned_on(world, priced_type, patient_id, "26")
    set_entry_status(user=world["doctor"], entry=unasked, status="completed")

    r = world["c"]["reception"].post(
        "/api/v1/claims/",
        {"company": company.pk, "month": month_start().isoformat()},
        format="json",
    )
    assert r.status_code == 403, r.json()  # reception reads claims, it does not build them

    r = world["c"]["accountant"].post(
        "/api/v1/claims/",
        {"company": company.pk, "month": month_start().isoformat()},
        format="json",
    )
    assert r.status_code == 201, r.json()
    batch = ClaimBatch.objects.get(pk=r.json()["id"])
    assert sorted(batch.lines.values_list("entry_id", flat=True)) == [approved.pk, partial.pk]
    assert batch.claimed_pt == 250_000 + 150_000
    assert r.json()["lines_count"] == 2


def test_a_batch_with_nothing_eligible_is_refused_and_creates_no_row(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    # Planned but never asked, so there is nothing the company carries this month.
    planned_on(world, priced_type, patient_id, "26")

    r = world["c"]["accountant"].post(
        "/api/v1/claims/",
        {"company": company.pk, "month": month_start().isoformat()},
        format="json",
    )
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "claim_batch_empty"
    assert ClaimBatch.objects.count() == 0
    assert ClaimLine.objects.count() == 0


def test_one_batch_per_company_and_month(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    body = {"company": company.pk, "month": month_start().isoformat()}
    first = world["c"]["accountant"].post("/api/v1/claims/", body, format="json")
    second = world["c"]["accountant"].post("/api/v1/claims/", body, format="json")
    assert first.status_code == 201, first.json()
    assert second.json()["id"] == first.json()["id"]
    assert ClaimLine.objects.filter(entry=entry).count() == 1
    assert ClaimBatch.objects.count() == 1


def test_a_sent_batch_is_not_rebuilt(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    body = {"company": company.pk, "month": month_start().isoformat()}
    batch_id = world["c"]["accountant"].post("/api/v1/claims/", body, format="json").json()["id"]
    assert world["c"]["accountant"].post(f"/api/v1/claims/{batch_id}/submit/").status_code == 200
    again = world["c"]["accountant"].post("/api/v1/claims/", body, format="json")
    assert again.status_code == 409, again.json()
    assert again.json()["error"]["code"] == "claim_batch_closed"


def test_a_batch_is_not_closed_on_a_lump_sum(world, priced_type, reviewer):
    """Youssef, 09:30, 8 Dec: reception never types an amount, so a month is never closed on one.

    Every line carries the figure the company put on it, and until it does there is nothing to
    close the month against: the system does not spread a total over the lines.
    """
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    body = {"company": company.pk, "month": month_start().isoformat()}
    batch_id = world["c"]["accountant"].post("/api/v1/claims/", body, format="json").json()["id"]

    early = world["c"]["accountant"].post(
        f"/api/v1/claims/{batch_id}/settle/", {"paid": "1000.00"}, format="json"
    )
    assert early.status_code == 409, early.json()  # send it before settling it
    assert early.json()["error"]["code"] == "claim_batch_open"

    world["c"]["accountant"].post(f"/api/v1/claims/{batch_id}/submit/")
    lump = world["c"]["accountant"].post(
        f"/api/v1/claims/{batch_id}/settle/", {"paid": "2500.00"}, format="json"
    )
    assert lump.status_code == 409, lump.json()
    assert lump.json()["error"]["code"] == "claim_batch_needs_line_figures"
    batch = ClaimBatch.objects.get(pk=batch_id)
    assert batch.status == ClaimBatchStatus.SUBMITTED
    assert batch.paid_pt == 0


def test_the_company_total_must_equal_the_lines_to_the_piaster(world, priced_type, reviewer):
    """One piaster apart means one of the two records is wrong, and the system does not pick."""
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    claim_service.submit_batch(user=world["users"]["owner"], batch_id=batch.pk)
    line = batch.lines.get(entry=entry)
    short = world["c"]["owner"].post(
        f"/api/v1/claims/lines/{line.pk}/settle/",
        {"status": "short", "paid": "1000.00", "reason": "الشركة دفعت أقل"},
        format="json",
    )
    assert short.status_code == 200, short.json()

    for wrong in ("1000.01", "2500.00"):
        r = world["c"]["accountant"].post(
            f"/api/v1/claims/{batch.pk}/settle/", {"paid": wrong}, format="json"
        )
        assert r.status_code == 409, (wrong, r.json())
        assert r.json()["error"]["code"] == "claim_lines_do_not_add_up"

    # The figure the lines themselves add up to closes it, and the status follows that figure.
    right = world["c"]["accountant"].post(
        f"/api/v1/claims/{batch.pk}/settle/", {"paid": "1000.00"}, format="json"
    )
    assert right.status_code == 200, right.json()
    assert right.json()["status"] == ClaimBatchStatus.PARTIAL
    assert right.json()["paid"] == "1000.00"


def test_the_batch_closes_on_the_sum_of_its_lines(world, priced_type, reviewer):
    """A month answered line by line closes at the figure its lines add up to."""
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    claim_service.submit_batch(user=world["users"]["owner"], batch_id=batch.pk)
    line = batch.lines.get(entry=entry)
    paid = world["c"]["owner"].post(
        f"/api/v1/claims/lines/{line.pk}/settle/", {"status": "paid"}, format="json"
    )
    assert paid.status_code == 200, paid.json()

    closed = world["c"]["accountant"].post(
        f"/api/v1/claims/{batch.pk}/settle/", {"paid": "2500.00"}, format="json"
    )
    assert closed.status_code == 200, closed.json()
    assert closed.json()["status"] == ClaimBatchStatus.PAID
    assert closed.json()["paid"] == "2500.00"
    assert closed.json()["settled_at"] is not None


def test_a_payment_above_the_month_s_claim_is_still_refused(world, priced_type, reviewer):
    """The guard stays, though the paths the screens take can no longer reach it.

    `claimed` is the sum of the lines now, and answering the lines closes the month on that sum by
    itself, so nothing a person types can pay above the claim. A guard is still a guard: a batch
    whose claimed figure fell behind its own lines - a repaired line, a restored row - must not
    close on a figure above the claim.
    """
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    claim_service.submit_batch(user=world["users"]["owner"], batch_id=batch.pk)
    line = batch.lines.get(entry=entry)
    paid = world["c"]["owner"].post(
        f"/api/v1/claims/lines/{line.pk}/settle/", {"status": "paid"}, format="json"
    )
    assert paid.status_code == 200, paid.json()

    # The state the service can no longer build: the batch's own figure behind its lines.
    ClaimBatch.objects.filter(pk=batch.pk).update(claimed_pt=100_000)
    batch.refresh_from_db()
    was = (batch.status, batch.paid_pt, batch.settled_at)

    above = world["c"]["accountant"].post(
        f"/api/v1/claims/{batch.pk}/settle/", {"paid": "2500.00"}, format="json"
    )
    assert above.status_code == 400, above.json()
    assert above.json()["error"]["code"] == "paid_above_claim"
    batch.refresh_from_db()
    assert (batch.status, batch.paid_pt, batch.settled_at) == was


def test_a_rejection_takes_the_procedure_out_of_an_open_batch(world, priced_type, reviewer):
    """A late rejection drops the line while the month is still open."""
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    assert batch.lines.count() == 1
    assert ClaimBatch.objects.get(pk=batch.pk).claimed_pt == 250_000
    decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    assert ClaimLine.objects.filter(entry=entry).count() == 0
    assert ClaimBatch.objects.get(pk=batch.pk).claimed_pt == 0


def test_a_repeated_late_decision_writes_nothing_new(world, priced_type, reviewer):
    """The second decision is measured against the share the entry carries now (rule 35)."""
    _, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    decide(reviewer, late_ask(world, entry), status="partial", approved_percent="60.00")
    entry.refresh_from_db()
    assert claim_service.company_share_pt(entry) == 150_000
    decide(reviewer, late_ask(world, entry), status="partial", approved_percent="60.00")
    entry.refresh_from_db()
    assert claim_service.company_share_pt(entry) == 150_000
    assert patient_share_pt(entry) == 100_000
    assert EntryAdjustment.objects.filter(entry=entry).count() == 1


def test_a_late_approval_after_a_late_rejection_restores_the_company_share(
    world, priced_type, reviewer
):
    _, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    entry.refresh_from_db()
    assert claim_service.company_share_pt(entry) == 0
    decide(reviewer, late_ask(world, entry), status="approved")
    entry.refresh_from_db()
    assert claim_service.company_share_pt(entry) == 250_000
    assert patient_share_pt(entry) == 0


def test_a_late_decision_on_an_invoiced_procedure_bills_the_patient_the_difference(
    world, priced_type, reviewer
):
    """The completion issues its own bill, so the procedure is invoiced before the desk touches
    anything, and the company's later answer still has to land (Youssef, 7 Dec).

    The bill that was already issued is never edited: what the company gave up is a second charge
    on a bill of its own, so the money is real and collectable instead of unrecorded."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    assert entry.invoice_line_id is not None
    first = entry.invoice_line.invoice
    first_line_id = entry.invoice_line_id
    first_number, first_total = first.number, first.total_pt
    owner = world["users"]["owner"]
    assert (first.status, first_total) == (InvoiceStatus.ISSUED, 100_000)
    assert patient_balance_pt(owner, patient_id) == 100_000

    r = decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()

    # The answer is recorded and the money moved beside the freeze, not inside it.
    assert ApprovalRequest.objects.filter(entry=entry, status="rejected").count() == 1
    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.company_share_delta_pt, row.patient_share_delta_pt) == (-150_000, 150_000)
    assert row.reason == "غير مغطى"
    assert patient_share_pt(entry) == 250_000

    # The bill that was already issued is untouched: same number, same total, same line.
    entry.refresh_from_db()
    first.refresh_from_db()
    assert entry.invoice_line_id == first_line_id
    assert (first.number, first.total_pt) == (first_number, first_total)
    assert first.lines.get(pk=first_line_id).total_pt == 100_000

    # What the company gave up is a bill of its own, and the patient owes it.
    second = (
        Invoice.objects.filter(patient_id=patient_id, status=InvoiceStatus.ISSUED)
        .exclude(pk=first.pk)
        .get()
    )
    assert second.total_pt == 150_000
    assert second.number != first_number
    assert patient_balance_pt(owner, patient_id) == 250_000

    # The charge is audited with its own numbers, in the decision's transaction.
    log = AuditLog.objects.get(
        object_type="invoice", object_id=str(second.pk), action="invoice.charge_from_decision"
    )
    assert log.after["amount_pt"] == 150_000
    assert log.after["entry"] == entry.pk
    assert log.after["total"] == 150_000


def test_the_difference_joins_the_draft_the_desk_is_building(world, priced_type, reviewer):
    """With a bill already open at the desk, the share the company gave up joins that bill
    instead of opening a second one for the same patient."""
    _, patient_id = company_patient(world)
    owner = world["users"]["owner"]
    patient = Patient.objects.get(pk=patient_id)
    invoiced = completed_entry(
        world, reviewer, priced_type, patient_id, "16", status="partial", approved_percent="60.00"
    )
    # A second procedure that ends up owing the patient money, which is what a draft can be built
    # from: nothing bills it until the desk says so.
    owing = completed_entry(world, reviewer, priced_type, patient_id, "17", status="approved")
    decide(reviewer, late_ask(world, owing), status="rejected", reason="غير مغطى")
    open_shift(user=owner, branch_id=patient.branch_id, opening_float_pt=0)
    draft = create_draft_from_entries(user=owner, patient=patient, entry_ids=[owing.pk])
    assert (draft.status, draft.total_pt) == (InvoiceStatus.DRAFT, 250_000)

    r = decide(reviewer, late_ask(world, invoiced), status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()
    draft.refresh_from_db()
    assert draft.status == InvoiceStatus.DRAFT, "the desk decides when its draft issues"
    assert draft.total_pt == 250_000 + 150_000
    assert draft.lines.filter(is_deleted=False).count() == 2
    # The issued bill and this draft: no third bill was opened for the difference.
    assert Invoice.objects.filter(patient_id=patient_id).count() == 2


def test_an_invoiced_rejection_takes_the_line_out_of_the_open_batch(world, priced_type, reviewer):
    """The month's claim follows the answer even when the procedure is already billed."""
    company, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    assert batch.claimed_pt == 150_000
    r = decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()
    assert ClaimLine.objects.filter(entry=entry).count() == 0
    assert ClaimBatch.objects.get(pk=batch.pk).claimed_pt == 0


def test_an_open_batch_line_follows_a_later_decision(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    assert ClaimLine.objects.get(entry=entry).amount_pt == 250_000
    decide(reviewer, late_ask(world, entry), status="partial", approved_percent="60.00")
    assert ClaimLine.objects.get(entry=entry).amount_pt == 150_000
    assert ClaimBatch.objects.get(pk=batch.pk).claimed_pt == 150_000


def test_a_late_decision_after_the_batch_is_sent_is_refused(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    claim_service.submit_batch(user=world["users"]["owner"], batch_id=batch.pk)
    r = decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "claim_batch_sent"


def test_claims_are_centre_wide_and_closed_to_reception_and_doctors(world, priced_type, reviewer):
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    world["c"]["accountant"].post(
        "/api/v1/claims/",
        {"company": company.pk, "month": month_start().isoformat()},
        format="json",
    )
    assert reviewer.get("/api/v1/claims/").status_code == 200
    assert world["c"]["reception"].get("/api/v1/claims/").status_code == 403
    assert logged_in_client(world["doctor"]).get("/api/v1/claims/").status_code == 403


def test_a_branch_manager_has_no_claim_access_at_all(world, priced_type, reviewer, make_user):
    """Claims are centre-wide, so a manager's branch grants nothing: 403 on list, detail, create."""
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    batch = claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )
    manager = logged_in_client(make_user("branch_manager", ["SM"]))
    assert manager.get("/api/v1/claims/").status_code == 403
    assert manager.get(f"/api/v1/claims/{batch.pk}/").status_code == 403
    created = manager.post(
        "/api/v1/claims/",
        {"company": company.pk, "month": month_start().isoformat()},
        format="json",
    )
    assert created.status_code == 403, created.json()
    assert manager.post(f"/api/v1/claims/{batch.pk}/submit/").status_code == 403


def test_the_billable_tab_reads_a_decision_that_landed_after_completion(
    world, priced_type, reviewer
):
    """The invoice and the balance read the adjustment, so the billable rows must read it too."""
    _, patient_id = company_patient(world)
    entry = completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    decide(reviewer, late_ask(world, entry), status="rejected", reason="غير مغطى")
    rows = world["c"]["reception"].get(f"/api/v1/patients/{patient_id}/billable/").json()
    row = next(r for r in rows if r["id"] == entry.pk)
    assert (row["company_share"], row["patient_share"]) == ("0.00", "2500.00")


def test_a_late_approval_on_an_invoiced_procedure_is_recorded_and_the_balance_drops(
    world, priced_type, reviewer
):
    """The company approving after the bill is out is money the clinic is owed, so it is recorded,
    not refused: the adjustment row lands beside the freeze, the month's line follows it, the
    issued bill stays exactly as it was, and the patient's balance drops by the company's share
    (Main, 8 Dec). Refusing it left the month short with no record on either side."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    owner = world["users"]["owner"]
    bill = entry.invoice_line.invoice
    bill_number, bill_total, line_id = bill.number, bill.total_pt, entry.invoice_line_id
    assert (bill_total, patient_balance_pt(owner, patient_id)) == (100_000, 100_000)

    r = decide(reviewer, late_ask(world, entry), status="approved")
    assert r.status_code == 200, r.json()

    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.company_share_delta_pt, row.patient_share_delta_pt) == (100_000, -100_000)
    assert claim_service.company_share_pt(entry) == 250_000
    assert ApprovalRequest.objects.filter(entry=entry, status="approved").count() == 1

    # The bill that was already issued is untouched: same number, same total, same line.
    bill.refresh_from_db()
    assert (bill.number, bill.total_pt) == (bill_number, bill_total)
    assert bill.lines.get(pk=line_id).total_pt == 100_000

    # What the company took back, the patient no longer owes.
    assert patient_balance_pt(owner, patient_id) == 0


def test_a_late_approval_after_the_patient_paid_asks_for_the_excess_back(
    world, priced_type, reviewer
):
    """The patient settled the bill, then the company covered more of it: what he handed over
    beyond what he now owes waits as a refund request on the screen that already exists, and his
    balance is clear. Nothing new is shown to the patient (Main, 8 Dec)."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    owner = world["users"]["owner"]
    bill = entry.invoice_line.invoice
    open_shift(user=owner, branch_id=bill.branch_id, opening_float_pt=0)
    paid = world["c"]["owner"].post(
        f"/api/v1/invoices/{bill.pk}/payments/",
        {"method": "cash", "amount": "1000.00"},
        format="json",
    )
    assert paid.status_code == 201, paid.json()
    assert patient_balance_pt(owner, patient_id) == 0

    r = decide(reviewer, late_ask(world, entry), status="approved")
    assert r.status_code == 200, r.json()

    ask_row = RefundRequest.objects.get(invoice=bill)
    assert (ask_row.amount_pt, ask_row.status) == (100_000, RefundStatus.REQUESTED)
    bill.refresh_from_db()
    assert bill.total_pt == 100_000
    # The bill asks nothing now and he paid it in full, so the account carries his 1,000.00 as a
    # credit the request names, the same way an unapplied deposit reads.
    assert patient_balance_pt(owner, patient_id) == -100_000


def _pay(world, bill, amount: str):
    owner = world["users"]["owner"]
    open_shift(user=owner, branch_id=bill.branch_id, opening_float_pt=0)
    paid = world["c"]["owner"].post(
        f"/api/v1/invoices/{bill.pk}/payments/", {"method": "cash", "amount": amount}, format="json"
    )
    assert paid.status_code == 201, paid.json()
    return paid.json()


def test_a_second_late_drop_asks_back_what_the_bill_no_longer_owes(world, priced_type, reviewer):
    """The answer that finally crosses the line asks for all of it, not only its own drop (Main, 8
    Dec). Reading this decision's amount alone leaves money the clinic holds for him unrecorded."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="rejected", reason="غير مغطى"
    )
    owner = world["users"]["owner"]
    bill = entry.invoice_line.invoice
    assert bill.total_pt == 250_000
    _pay(world, bill, "1000.00")

    # The bill still asks 1,500.00 of him after this drop, so nothing is owed back yet.
    first = decide(reviewer, late_ask(world, entry), status="approved", approved_percent="40.00")
    assert first.status_code == 200, first.json()
    assert RefundRequest.objects.filter(invoice=bill).count() == 0

    second = decide(reviewer, late_ask(world, entry), status="approved", approved_percent="80.00")
    assert second.status_code == 200, second.json()
    # He paid 1,000.00 and now owes 500.00, so the account carries 500.00 for him and the request
    # names exactly that.
    assert patient_balance_pt(owner, patient_id) == -50_000
    assert RefundRequest.objects.get(invoice=bill).amount_pt == 50_000


def test_a_second_drop_tops_up_the_open_ask_instead_of_losing_it(world, priced_type, reviewer):
    """An ask already sitting on the payment is raised, not skipped: the money is still his."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="rejected", reason="غير مغطى"
    )
    owner = world["users"]["owner"]
    bill = entry.invoice_line.invoice
    _pay(world, bill, "2500.00")

    first = decide(reviewer, late_ask(world, entry), status="approved", approved_percent="60.00")
    assert first.status_code == 200, first.json()
    assert RefundRequest.objects.get(invoice=bill).amount_pt == 150_000

    second = decide(reviewer, late_ask(world, entry), status="approved", approved_percent="100.00")
    assert second.status_code == 200, second.json()
    rows = RefundRequest.objects.filter(invoice=bill)
    assert rows.count() == 1
    assert rows.get().amount_pt == 250_000
    assert patient_balance_pt(owner, patient_id) == -250_000


def test_a_drop_on_a_bill_a_deposit_paid_gives_the_deposit_back(world, priced_type, reviewer):
    """The bill took his deposit, then the company covered the procedure: the deposit is his again,
    not spent and unrecorded (Main, 8 Dec)."""
    _, patient_id = company_patient(world)
    owner = world["users"]["owner"]
    patient = Patient.objects.get(pk=patient_id)
    open_shift(user=owner, branch_id=patient.branch_id, opening_float_pt=0)
    advance = take_advance(user=owner, patient=patient, method="cash", amount_pt=100_000)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="rejected", reason="غير مغطى"
    )
    bill = entry.invoice_line.invoice
    assert (bill.total_pt, advance_remaining_pt(advance)) == (250_000, 0)

    r = decide(reviewer, late_ask(world, entry), status="approved")
    assert r.status_code == 200, r.json()
    assert AdvanceUse.objects.filter(invoice=bill, is_deleted=False).count() == 0
    assert advance_remaining_pt(advance) == 100_000
    assert RefundRequest.objects.filter(invoice=bill).count() == 0
    # The deposit is his again, so the balance shows it as credit exactly as any unapplied
    # deposit does: money the clinic is holding for him, not money he owes.
    assert patient_balance_pt(owner, patient_id) == -100_000


def test_the_refund_a_company_decision_creates_leaves_an_audit_row(world, priced_type, reviewer):
    """An ask written by a decision still leaves the trail the desk's own ask leaves (Main, 8 Dec):
    an audit row, and a reason long enough for the screen to show."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="partial", approved_percent="60.00"
    )
    bill = entry.invoice_line.invoice
    _pay(world, bill, "1000.00")

    r = decide(reviewer, late_ask(world, entry), status="approved")
    assert r.status_code == 200, r.json()
    row = RefundRequest.objects.get(invoice=bill)
    trail = AuditLog.objects.filter(
        object_type="refund_request", object_id=row.pk, action=AuditAction.CREATE
    )
    assert trail.count() == 1
    assert trail.get().actor_id == row.requested_by_id
    assert len(row.reason.strip()) >= MIN_REASON


def test_a_drop_blocked_by_an_approved_ask_is_asked_once_that_ask_is_paid(
    world, priced_type, reviewer, make_user
):
    """An approved, unpaid promise on the payment must not strand the rest for good (Main, 8 Dec).

    The system does not raise a reviewer's promise on its own. Instead the bill is settled again
    the moment the block clears, so the remainder is asked without another decision ever coming.
    """
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="rejected", reason="غير مغطى"
    )
    bill = entry.invoice_line.invoice
    # The desk that took the payment is the one that can hand it back (rule 38).
    payer = make_user("reception", ["MI"])
    open_shift(user=payer, branch_id=bill.branch_id, opening_float_pt=0)
    desk = logged_in_client(payer)
    taken = desk.post(
        f"/api/v1/invoices/{bill.pk}/payments/",
        {"method": "cash", "amount": "1000.00"},
        format="json",
    )
    assert taken.status_code == 201, taken.json()

    first = decide(reviewer, late_ask(world, entry), status="approved", insurance_amount="1600.00")
    assert first.status_code == 200, first.json()
    ask_row = RefundRequest.objects.get(invoice=bill)
    assert ask_row.amount_pt == 10_000
    approved = approve_refund(world, ask_row.pk)
    assert approved.status_code == 200, approved.json()

    second = decide(reviewer, late_ask(world, entry), status="approved", insurance_amount="2000.00")
    assert second.status_code == 200, second.json()
    # The promise holds its 100.00, so nothing new is asked while it stands.
    assert RefundRequest.objects.filter(invoice=bill).count() == 1

    paid = desk.post(f"/api/v1/refund-requests/{ask_row.pk}/pay/", {}, format="json")
    assert paid.status_code in (200, 201), paid.json()
    left = RefundRequest.objects.filter(invoice=bill, status=RefundStatus.REQUESTED)
    assert left.count() == 1
    assert left.get().amount_pt == 40_000


def test_the_statement_adds_up_when_a_drop_is_blocked_by_an_approved_ask(
    world, priced_type, reviewer
):
    """The rows must carry every drop the bill took, not only the part the balance could hold, or
    the statement and the balance tell two different stories (Main, 8 Dec)."""
    _, patient_id = company_patient(world)
    entry = completed_entry(
        world, reviewer, priced_type, patient_id, status="rejected", reason="غير مغطى"
    )
    owner = world["users"]["owner"]
    bill = entry.invoice_line.invoice
    _pay(world, bill, "1000.00")

    first = decide(reviewer, late_ask(world, entry), status="approved", insurance_amount="1600.00")
    assert first.status_code == 200, first.json()
    approve_refund(world, RefundRequest.objects.get(invoice=bill).pk)
    second = decide(reviewer, late_ask(world, entry), status="approved", insurance_amount="2000.00")
    assert second.status_code == 200, second.json()

    statement = patient_statement(patient_id)
    drops = [r for r in statement["rows"] if r["kind"] == "adjustment"]
    assert sum(r["amount_pt"] for r in drops) == -200_000
    # He paid 1,000.00 and the bill now asks 500.00, so the account carries 500.00 for him.
    assert statement["totals"]["remaining_pt"] == patient_balance_pt(owner, patient_id)
    assert statement["totals"]["remaining_pt"] == -50_000


def test_the_claim_list_refuses_a_company_filter_that_is_not_a_number(world, priced_type, reviewer):
    """Audit, 9 Dec: `?company=abc` answered 500; it answers 400, and a number still lists."""
    company, patient_id = company_patient(world)
    completed_entry(world, reviewer, priced_type, patient_id, status="approved")
    claim_service.open_batch(
        user=world["users"]["owner"], company_id=company.pk, month=month_start()
    )

    junk = reviewer.get("/api/v1/claims/?company=abc")
    assert junk.status_code == 400, junk.content
    assert junk.json()["error"]["code"] == "bad_company_id"

    rows = reviewer.get(f"/api/v1/claims/?company={company.pk}")
    assert rows.status_code == 200, rows.content
    assert len(rows.json()) == 1
