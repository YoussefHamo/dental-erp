"""One pull of claims to a company (spec 04 "التأمين والمطالبات", MONEY-RULES 36).

The batch is the company's side of the money. It collects the company share of every decided
procedure it holds: a rejection leaves the procedure out, an approval or a partial decision brings
it in, and a procedure nobody asked the company about never enters. The payer answers line by line,
and what a line does not pay moves to the patient there and then (نقطة 11 في النموذج المعتمد).
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    ClaimBatch,
    ClaimBatchStatus,
    ClaimLine,
    ClaimLineStatus,
    Company,
)

DECIDED = (ApprovalStatus.APPROVED, ApprovalStatus.PARTIAL)


def first_of_month(month: date) -> date:
    return month.replace(day=1)


def company_share_pt(entry: ToothEntry) -> int:
    """What the company carries on a completed procedure: the frozen share plus later decisions."""
    delta = entry.adjustments.aggregate(t=Sum("company_share_delta_pt"))["t"] or 0
    return entry.company_share_pt + delta


def _decided_approval(entry: ToothEntry) -> ApprovalRequest | None:
    return (
        ApprovalRequest.objects.filter(entry=entry, status__in=DECIDED, is_deleted=False)
        .order_by("-decided_at", "-pk")
        .first()
    )


def eligible_entries(company: Company, month: date) -> list[ToothEntry]:
    """Decided, completed in that month, still carrying a company share and not claimed yet."""
    start = first_of_month(month)
    rows = (
        ToothEntry.objects.filter(
            patient__company=company,
            status=ProcedureStatus.COMPLETED,
            is_deleted=False,
            claim_line__isnull=True,
            priced_at__year=start.year,
            priced_at__month=start.month,
        )
        .select_related("patient", "procedure_type")
        .order_by("pk")
    )
    return [entry for entry in rows if company_share_pt(entry) > 0 and _decided_approval(entry)]


def line_shortfall_pt(line: ClaimLine) -> int:
    """What the payer left on one line: the amount it was asked for minus what it paid.

    Nothing until the line is answered. A line still waiting on the company is not short, and a
    figure that read the whole line as shortfall would put money on the claim the payer never
    wrote (نقطة 12 في النموذج المعتمد: النقص بيتحسب من السطور المردود عليها)."""
    if line.status == ClaimLineStatus.UNSETTLED:
        return 0
    return max(line.amount_pt - line.settled_pt, 0)


def batch_shortfall_pt(batch: ClaimBatch) -> int:
    """The money the answered lines left unpaid, summed from the lines themselves.

    The header has to agree with the line under it, so a half-answered batch shows what its answered
    lines left rather than the claim minus a payment nobody has made yet. Zero while no line is
    answered: nothing is short before the payer writes. Once every line is answered this equals the
    batch's claim minus its payment, because both are kept as the sum of the same lines
    (`_recompute_batch`, `_settle_from_lines`).

    A batch settled by a hand-typed total rather than by line answers shows nothing here, though the
    money it did not pay is real: `settle_batch` writes `paid_pt` straight from that total. That is
    the open question on point 12, and `test_a_hand_typed_settlement_leaves_money_no_line_carries`
    pins it."""
    return sum(line_shortfall_pt(line) for line in batch.lines.all())


def _snapshot(batch: ClaimBatch) -> dict:
    return {
        "id": batch.pk,
        "company": batch.company_id,
        "month": batch.month.isoformat(),
        "status": batch.status,
        "claimed_pt": batch.claimed_pt,
        "paid_pt": batch.paid_pt,
    }


def _recount(batch: ClaimBatch, user: User) -> ClaimBatch:
    batch.claimed_pt = batch.lines.aggregate(t=Sum("amount_pt"))["t"] or 0
    batch.updated_by = user
    batch.save(update_fields=["claimed_pt", "updated_by", "updated_at"])
    return batch


@transaction.atomic
def open_batch(*, user: User, company_id: int, month: date, ip: str | None = None) -> ClaimBatch:
    """Build (or top up) the month's batch for a company. One batch per company per month."""
    company = Company.objects.filter(pk=company_id, is_deleted=False).first()
    if company is None:
        raise ValidationFailed("Unknown company.", code="unknown_company")
    start = first_of_month(month)
    entries = eligible_entries(company, start)
    batch = ClaimBatch.objects.filter(company=company, month=start, is_deleted=False).first()
    if batch is None:
        if not entries:
            raise ValidationFailed(
                "There is nothing to claim this month.", code="claim_batch_empty"
            )
        batch = ClaimBatch.objects.create(
            company=company, month=start, created_by=user, updated_by=user
        )
        record_audit(
            action=AuditAction.CREATE,
            actor=user,
            object_type="claim_batch",
            object_id=batch.pk,
            after=_snapshot(batch),
            ip=ip,
        )
    elif batch.status != ClaimBatchStatus.OPEN:
        raise InvariantViolation(
            "This month's batch is already sent to the company.", code="claim_batch_closed"
        )
    for entry in entries:
        ClaimLine.objects.create(
            batch=batch,
            entry=entry,
            amount_pt=company_share_pt(entry),
            created_by=user,
            updated_by=user,
        )
    return _recount(batch, user)


@transaction.atomic
def submit_batch(*, user: User, batch_id: int, ip: str | None = None) -> ClaimBatch:
    batch = ClaimBatch.objects.select_for_update().filter(pk=batch_id, is_deleted=False).first()
    if batch is None:
        raise ValidationFailed("Unknown claim batch.", code="unknown_claim_batch")
    if batch.status != ClaimBatchStatus.OPEN:
        raise InvariantViolation("This batch was already sent.", code="claim_batch_closed")
    if not batch.lines.exists():
        raise InvariantViolation("There is nothing to claim this month.", code="claim_batch_empty")
    before = _snapshot(batch)
    batch.status = ClaimBatchStatus.SUBMITTED
    batch.submitted_at = timezone.now()
    batch.updated_by = user
    batch.save(update_fields=["status", "submitted_at", "updated_by", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="claim_batch",
        object_id=batch.pk,
        before=before,
        after=_snapshot(batch),
        ip=ip,
    )
    return batch


@transaction.atomic
def settle_batch(
    *, user: User, batch_id: int, paid_pt: int, notes: str = "", ip: str | None = None
) -> ClaimBatch:
    """Record what the company paid: the whole claim, part of it, or nothing (late)."""
    batch = ClaimBatch.objects.select_for_update().filter(pk=batch_id, is_deleted=False).first()
    if batch is None:
        raise ValidationFailed("Unknown claim batch.", code="unknown_claim_batch")
    if batch.status == ClaimBatchStatus.OPEN:
        raise InvariantViolation("Send the batch before settling it.", code="claim_batch_open")
    from apps.insurance.models import ClaimLineStatus

    if batch.lines.exclude(status=ClaimLineStatus.UNSETTLED).exists():
        # From the first answer the lines are the single source of the figure; a hand-typed total
        # on top of them would disagree with the paper the company holds.
        raise InvariantViolation(
            "الشركة بترد سطر سطر. من أول رد، رقم المطالبة هو مجموع سطورها.",
            code="claim_batch_answered_by_lines",
        )
    if paid_pt < 0:
        raise ValidationFailed("A payment cannot be negative.", code="bad_paid_amount")
    if paid_pt > batch.claimed_pt:
        raise ValidationFailed(
            "The company cannot pay more than the month's claim.", code="paid_above_claim"
        )
    if paid_pt == batch.claimed_pt:
        status = ClaimBatchStatus.PAID
    elif paid_pt == 0:
        status = ClaimBatchStatus.LATE
    else:
        status = ClaimBatchStatus.PARTIAL
    before = _snapshot(batch)
    batch.status = status
    batch.paid_pt = paid_pt
    batch.settled_at = timezone.now()
    batch.notes = notes.strip()[:300]
    batch.updated_by = user
    batch.save(
        update_fields=[
            "status",
            "paid_pt",
            "settled_at",
            "notes",
            "updated_by",
            "updated_at",
        ]
    )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="claim_batch",
        object_id=batch.pk,
        before=before,
        after=_snapshot(batch),
        ip=ip,
    )
    return batch


def sync_line(*, entry: ToothEntry, user: User | None = None) -> None:
    """Keep an open batch's line on the share the entry actually carries (rule 36).

    A late decision changes what the company owes for the month, so the line follows it: rewritten
    to the new share, or dropped when the company owes nothing (a rejection).

    A procedure that is no longer completed owes nothing whatever its frozen share still says: the
    un-complete leaves the snapshot on the undo row, not on the entry, and a line for work that was
    taken back must not stay on a month the company will be asked to pay (reviewer, 7 Dec)."""
    line = (
        ClaimLine.objects.filter(entry=entry, is_deleted=False)
        .select_related("batch")
        .order_by("pk")
        .first()
    )
    if line is None:
        return
    batch = line.batch
    if batch.status != ClaimBatchStatus.OPEN:
        # A month already with the company is its paper: the line is not rewritten from here. The
        # one thing that still follows the entry is an answer, when the procedure came off
        # (قرار تنفيذي، 8 Dec).
        if entry.status != ProcedureStatus.COMPLETED:
            _reverse_answered_line(line, user)
        return
    amount = company_share_pt(entry) if entry.status == ProcedureStatus.COMPLETED else 0
    if amount <= 0:
        line.delete()
        _recount(batch, user or batch.created_by)
        return
    if line.amount_pt != amount:
        line.amount_pt = amount
        if user is not None:
            line.updated_by = user
        line.save(update_fields=["amount_pt", "updated_by", "updated_at"])
        _recount(batch, user or batch.created_by)


def _reverse_answered_line(line: ClaimLine, user: User | None) -> None:
    """Take an answered line's settlement back when its procedure came off (قرار تنفيذي، 8 Dec).

    The undo is never blocked because the company answered a claim: blocking a clinical correction
    because an accountant answered a line is the wrong way round. So the answer is reversed with
    it. The ledger row that moved the unpaid part to the patient is cancelled by its exact opposite
    when it is still standing (the chart's own reversal usually cancels it in the same
    transaction), the line goes back to owing nothing, and the batch's figure is recomputed from
    its lines. Both writes leave an audit row with the before they replaced.
    """
    from apps.insurance.models import ClaimLineStatus, EntryAdjustment

    if line.status == ClaimLineStatus.UNSETTLED and line.amount_pt == 0:
        return
    actor = user or line.updated_by or line.created_by
    before = {
        "amount_pt": line.amount_pt,
        "settled_pt": line.settled_pt,
        "status": line.status,
        "reason": line.reason,
    }
    live = list(EntryAdjustment.objects.filter(entry=line.entry, is_deleted=False))
    # Only the row this answer wrote comes back here. A late decision on the same procedure is
    # somebody else's money and stays standing; when the chart's own reversal has already
    # cancelled the lot in this transaction, the entry's net is zero and nothing is written.
    own = [row for row in live if row.claim_line_id == line.pk]
    net_all = sum(row.company_share_delta_pt for row in live)
    net_company = sum(row.company_share_delta_pt for row in own)
    net_patient = sum(row.patient_share_delta_pt for row in own)
    net_gross = sum(row.gross_delta_pt for row in own)
    if net_all and (net_company or net_patient or net_gross):
        # One row cancels the net, the way the chart's own reversal does: a second reversal of the
        # same line finds the net at zero and writes nothing instead of piling a mirror on a mirror.
        EntryAdjustment.objects.create(
            entry=line.entry,
            company_share_delta_pt=-net_company,
            patient_share_delta_pt=-net_patient,
            gross_delta_pt=-net_gross,
            reason="تراجع عن الإجراء بعد رد الشركة"[:300],
            applied_by=actor,
            created_by=actor,
            updated_by=actor,
        )
    charged = line.charge_invoice_line
    line.amount_pt = 0
    line.settled_pt = 0
    line.status = ClaimLineStatus.UNSETTLED
    line.settled_at = None
    line.settled_by = None
    line.charge_invoice_line = None
    line.updated_by = actor
    line.save()
    if charged is not None:
        # The patient is not left holding a bill for work that came off the chart, and the bill
        # still shows why the charge went away (قرار تنفيذي، 8 Dec).
        from apps.billing.services.completed import reverse_moved_charge

        reverse_moved_charge(charged, reason="تراجع عن الإجراء بعد رد الشركة", actor=actor)
    record_audit(
        action=AuditAction.UPDATE,
        actor=actor,
        branch=line.entry.patient.branch,
        object_type="claim_line",
        object_id=line.pk,
        before=before,
        after={
            "amount_pt": line.amount_pt,
            "settled_pt": line.settled_pt,
            "status": line.status,
            "reason": "",
        },
        reason="تراجع عن الإجراء بعد رد الشركة",
    )
    _recompute_batch(line.batch, actor)


def _recompute_batch(batch: ClaimBatch, user: User) -> ClaimBatch:
    """The batch's figure after a line changed under it: the sum of its own lines, audited."""
    before = _snapshot(batch)
    lines = list(batch.lines.all())
    batch.claimed_pt = sum(line.amount_pt for line in lines)
    if batch.status != ClaimBatchStatus.SUBMITTED:
        paid = sum(line.settled_pt for line in lines)
        if paid >= batch.claimed_pt:
            batch.status = ClaimBatchStatus.PAID
        elif paid == 0:
            batch.status = ClaimBatchStatus.LATE
        else:
            batch.status = ClaimBatchStatus.PARTIAL
        batch.paid_pt = paid
        batch.settled_at = timezone.now()
    batch.updated_by = user
    batch.save(
        update_fields=["claimed_pt", "paid_pt", "status", "settled_at", "updated_by", "updated_at"]
    )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="claim_batch",
        object_id=batch.pk,
        before=before,
        after=_snapshot(batch),
        reason="تراجع عن الإجراء بعد رد الشركة",
    )
    return batch


def open_batch_for(entry: ToothEntry) -> ClaimBatch | None:
    """The open batch carrying this procedure, if one does."""
    line = ClaimLine.objects.filter(entry=entry).select_related("batch").first()
    return None if line is None else line.batch


def _settle_from_lines(batch: ClaimBatch, user: User, *, ip: str | None = None) -> ClaimBatch:
    """The batch's figure is what its own lines say, once every line has an answer.

    It never moves money: the unpaid part of a line is settled by `settle_line`, in the one place
    that writes the adjustment, so reconciling a batch cannot charge the patient a second time.
    It writes the same audit row as a hand settlement: the figure it replaces is a fact the books
    have to keep, whichever of the two routes set it (reviewer, 8 Dec).
    """
    from apps.insurance.models import ClaimLineStatus

    lines = list(batch.lines.all())
    if not lines or any(line.status == ClaimLineStatus.UNSETTLED for line in lines):
        return batch
    paid = sum(line.settled_pt for line in lines)
    if paid >= batch.claimed_pt:
        status = ClaimBatchStatus.PAID
    elif paid == 0:
        status = ClaimBatchStatus.LATE
    else:
        status = ClaimBatchStatus.PARTIAL
    before = _snapshot(batch)
    batch.paid_pt = paid
    batch.status = status
    batch.settled_at = timezone.now()
    batch.updated_by = user
    batch.save(update_fields=["paid_pt", "status", "settled_at", "updated_by", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="claim_batch",
        object_id=batch.pk,
        before=before,
        after=_snapshot(batch),
        ip=ip,
    )
    return batch


@transaction.atomic
def settle_line(
    *,
    user: User,
    line_id: int,
    status: str,
    paid_pt: int = 0,
    reason: str = "",
    ip: str | None = None,
) -> ClaimLine:
    """Record the payer's answer on one line, and move what it does not pay to the patient.

    The money moves here and only here: one adjustment row per line, which the database enforces,
    and the batch's own figure is summed from its lines without touching the patient. A line is
    answered once; a second answer is refused rather than added on top.
    """
    from apps.billing.services.completed import charge_moved_to_patient
    from apps.billing.services.invoices import MIN_REASON
    from apps.insurance.models import ClaimLineStatus, EntryAdjustment

    line = (
        ClaimLine.objects.select_for_update(of=("self",))
        .select_related("batch", "entry__patient", "entry__invoice_line")
        .filter(pk=line_id, is_deleted=False)
        .first()
    )
    if line is None:
        raise ValidationFailed("Unknown claim line.", code="unknown_claim_line")
    if line.entry.patient.branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    batch = line.batch
    if line.status != ClaimLineStatus.UNSETTLED:
        raise InvariantViolation("السطر ده اترد خلاص.", code="claim_line_answered")
    if batch.status == ClaimBatchStatus.OPEN:
        raise InvariantViolation(
            "Send the batch before the payer answers it.", code="claim_batch_open"
        )
    if batch.status != ClaimBatchStatus.SUBMITTED:
        raise InvariantViolation(
            "المطالبة اتقفلت خلاص. الرد على السطور لمطالبة لسه مستنية الشركة.",
            code="claim_batch_settled",
        )
    if status not in (
        ClaimLineStatus.PAID,
        ClaimLineStatus.SHORT,
        ClaimLineStatus.REJECTED,
    ):
        raise ValidationFailed("Unknown answer.", code="bad_line_answer")
    amount = line.amount_pt
    if status == ClaimLineStatus.PAID:
        paid = amount
    elif status == ClaimLineStatus.REJECTED:
        paid = 0
    else:
        paid = int(paid_pt)
        if paid <= 0 or paid >= amount:
            raise ValidationFailed(
                "A short payment is more than nothing and less than the line.",
                code="bad_short_amount",
            )
    if status != ClaimLineStatus.PAID and len(reason.strip()) < MIN_REASON:
        raise ValidationFailed(
            "الرفض أو النقص محتاج سبب.",
            field_errors={"reason": ["required"]},
            code="line_reason_required",
        )
    unpaid = amount - paid
    entry = line.entry
    line.status = status
    line.settled_pt = paid
    line.reason = reason.strip()[:300]
    line.settled_at = timezone.now()
    line.settled_by = user
    line.updated_by = user
    line.save()
    if unpaid > 0:
        # One row per line, and the patient carries what the company stopped carrying.
        EntryAdjustment.objects.create(
            entry=entry,
            claim_line=line,
            company_share_delta_pt=-unpaid,
            patient_share_delta_pt=unpaid,
            gross_delta_pt=0,
            reason=line.reason or "رد الشركة على سطر في المطالبة",
            applied_by=user,
            created_by=user,
            updated_by=user,
        )
        if entry.invoice_line_id is not None:
            charged = charge_moved_to_patient(entry, unpaid, actor=user, ip=ip)
            if charged is not None:
                # The pointer is what lets the undo find the charge again and take it back.
                line.charge_invoice_line = charged
                line.save(update_fields=["charge_invoice_line", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=entry.patient.branch,
        object_type="claim_line",
        object_id=line.pk,
        after={
            "status": line.status,
            "settled_pt": line.settled_pt,
            "amount_pt": amount,
            "reason": line.reason,
        },
        reason=line.reason,
        ip=ip,
    )
    _settle_from_lines(batch, user, ip=ip)
    return line
