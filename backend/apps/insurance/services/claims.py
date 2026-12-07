"""The month's claim batch to a company (spec 04 "التأمين والمطالبات", MONEY-RULES 36).

The batch is the company's side of the money. It collects the company share of every decided
procedure completed in the month: a rejection leaves the procedure out, an approval or a partial
decision brings it in, and a procedure nobody asked the company about never enters. Settlement -
paid, partial or late - is recorded on the batch, not as a colour on the procedure.
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    ClaimBatch,
    ClaimBatchStatus,
    ClaimLine,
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
        ClaimLine.objects.filter(entry=entry, batch__status=ClaimBatchStatus.OPEN)
        .select_related("batch")
        .first()
    )
    if line is None:
        return
    batch = line.batch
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


def open_batch_for(entry: ToothEntry) -> ClaimBatch | None:
    """The open batch carrying this procedure, if one does."""
    line = ClaimLine.objects.filter(entry=entry).select_related("batch").first()
    return None if line is None else line.batch
