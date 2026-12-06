"""The complaint queue: open, handled, closed (docs/spec/crm.md).

A complaint is the branch's, not one person's: no assignment, and whoever handles it is recorded.
The queue reads oldest first so nothing sinks because it is quiet.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit
from apps.crm.models import Complaint, ComplaintStatus
from apps.crm.selectors import branch_for_crm, complaints_for_user
from apps.crm.services.contacts import patient_or_404, require_complaint_right


def complaint_for_user(user: User, pk: int) -> Complaint:
    row = complaints_for_user(user).filter(pk=pk).first()
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


def _locked_for_user(user: User, pk: int) -> Complaint:
    """The complaint, locked for the rest of the transaction.

    Two people pressing "اتظبطت" on the same complaint at the same instant must not both pass the
    status check: the second would overwrite the first's note. The lock is taken before the check,
    so the second one waits, then reads the status the first one wrote and is refused.
    """
    row = for_user(Complaint.objects.select_for_update(), user).filter(pk=pk).first()
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


def _snapshot(row: Complaint) -> dict:
    return {
        "patient": row.patient_id,
        "channel": row.channel,
        "subject": row.subject,
        "status": row.status,
        "handled_by": row.handled_by_id,
        "resolution": row.resolution,
    }


@transaction.atomic
def open_complaint(
    *,
    user: User,
    patient_id: int,
    channel: str,
    subject: str,
    branch_id: int | None = None,
    ip: str | None = None,
) -> Complaint:
    """A complaint is not gated on the channel: the call centre raises one from a phone call and
    moderation raises one from a WhatsApp, so the right to raise it is `crm.complaint_manage` and
    nothing else (Main, 6 Dec)."""
    branch = branch_for_crm(user, branch_id)
    if branch is None:
        raise NotFoundInBranch("Not found.")
    require_complaint_right(user)
    if len(subject.strip()) < 3:
        raise ValidationFailed(
            "الشكوى محتاجة موضوع.", field_errors={"subject": ["required"]}, code="crm_subject"
        )
    row = Complaint.objects.create(
        branch=branch,
        patient=patient_or_404(patient_id),
        channel=channel,
        subject=subject.strip()[:200],
        status=ComplaintStatus.OPEN,
        opened_by=user,
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="crm_complaint",
        object_id=row.pk,
        after=_snapshot(row),
        reason=row.subject,
        ip=ip,
    )
    return row


@transaction.atomic
def handle_complaint(
    *, user: User, complaint_id: int, resolution: str, ip: str | None = None
) -> Complaint:
    """Someone in the branch takes it and says what was done. The name stays on the row."""
    require_complaint_right(user)
    row = _locked_for_user(user, complaint_id)
    if row.status != ComplaintStatus.OPEN:
        raise InvariantViolation("الشكوى دي اتظبطت خلاص.", code="crm_complaint_closed")
    if len(resolution.strip()) < 3:
        raise ValidationFailed(
            "اكتب إيه اللي اتعمل.", field_errors={"resolution": ["required"]}, code="crm_resolution"
        )
    before = _snapshot(row)
    row.status = ComplaintStatus.HANDLED
    row.handled_by = user
    row.resolution = resolution.strip()[:1000]
    row.handled_at = timezone.now()
    row.updated_by = user
    row.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="crm_complaint",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        reason=row.resolution,
        ip=ip,
    )
    return row


@transaction.atomic
def close_complaint(*, user: User, complaint_id: int, ip: str | None = None) -> Complaint:
    """Closing is a separate act: handled means the branch did something, closed means it is done
    with. Only a handled complaint can be closed."""
    require_complaint_right(user)
    row = _locked_for_user(user, complaint_id)
    if row.status != ComplaintStatus.HANDLED:
        raise InvariantViolation("الشكوى لازم تتظبط الأول.", code="crm_complaint_not_handled")
    before = _snapshot(row)
    row.status = ComplaintStatus.CLOSED
    row.closed_at = timezone.now()
    row.updated_by = user
    row.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=row.branch,
        object_type="crm_complaint",
        object_id=row.pk,
        before=before,
        after=_snapshot(row),
        ip=ip,
    )
    return row
