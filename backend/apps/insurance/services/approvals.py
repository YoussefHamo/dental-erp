"""The approval request cycle (spec 04, slice 5, MONEY-RULES 34-35)."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.billing.services.pricing import grade_of, price_for
from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.permissions import needs_money_edit
from apps.core.permissions_registry import P, RoleCode
from apps.core.services.audit import record_audit
from apps.core.services.notifications import holders_of, notify
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    CompanyKind,
    EntryAdjustment,
)


def _company_of(entry: ToothEntry):
    patient = entry.patient
    if patient.payer_type != "corporate" or patient.company_id is None:
        raise InvariantViolation(
            "This procedure is not carried by a company, so there is nothing to approve.",
            code="not_a_company_patient",
        )
    return patient.company


def _expected_company_share(entry: ToothEntry, company) -> int:
    """The company's share at today's prices, or 0 while no price applies yet."""
    procedure = entry.procedure_type.billing_procedure
    if procedure is None or entry.doctor_id is None:
        return 0
    try:
        grade = grade_of(entry.doctor_id)
        row = price_for(
            procedure,
            entry.branch_id,
            grade,
            timezone.localdate(),
            company=None if company.kind == CompanyKind.PERCENT else company,
        )
    except InvariantViolation:
        return 0
    if company.kind == CompanyKind.PERCENT:
        return row.amount_pt * (company.share_percent_bp or 0) // 10_000
    return row.amount_pt * entry.patient.coverage_percent_bp // 10_000


@transaction.atomic
def request_approval(
    *, user: User, entry: ToothEntry, reason: str = "", ip: str | None = None
) -> ApprovalRequest:
    """Reception starts the request at planning (spec 03: no phone calls, no paper)."""
    entry = (
        ToothEntry.objects.select_for_update(of=("self",))
        .select_related("patient", "procedure_type")
        .get(pk=entry.pk)
    )
    company = _company_of(entry)
    if entry.status not in (
        ProcedureStatus.PLANNED,
        ProcedureStatus.IN_PROGRESS,
        ProcedureStatus.COMPLETED,
    ):
        raise InvariantViolation(
            "Ask for the approval before the procedure is completed.", code="entry_not_planned"
        )
    if entry.status == ProcedureStatus.COMPLETED and entry.gross_pt is None:
        raise InvariantViolation(
            "This procedure was completed without a price.", code="entry_not_priced"
        )
    if ApprovalRequest.objects.filter(entry=entry, status=ApprovalStatus.REQUESTED).exists():
        raise InvariantViolation(
            "This procedure already has an open request.", code="approval_open"
        )
    # Asking again after a rejection is allowed, but the second ask says why (rule 35).
    previous = (
        ApprovalRequest.objects.filter(entry=entry, is_deleted=False, decided_at__isnull=False)
        .order_by("-decided_at", "-pk")
        .first()
    )
    if previous is not None and previous.status == ApprovalStatus.REJECTED and not reason.strip():
        raise ValidationFailed(
            "The company rejected this procedure before; say why you are asking again.",
            field_errors={"reason": ["Required after a rejection."]},
            code="reask_reason_required",
        )
    request = ApprovalRequest.objects.create(
        patient=entry.patient,
        entry=entry,
        company=company,
        requested_amount_pt=(
            entry.company_share_pt
            if entry.status == ProcedureStatus.COMPLETED
            else _expected_company_share(entry, company)
        ),
        reask_reason=reason.strip()[:300],
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=entry.branch,
        object_type="insurance.ApprovalRequest",
        object_id=request.pk,
        after={
            "entry": entry.pk,
            "company": company.pk,
            "requested_amount_pt": request.requested_amount_pt,
        },
        ip=ip,
    )
    _notify_reviewers(request, requester=user, entry=entry)
    return request


def _notify_reviewers(request: ApprovalRequest, *, requester: User, entry: ToothEntry) -> None:
    """The company reviewer hears of a new request at once, with who, which patient, what.

    A branch with no reviewer of its own falls back to the owner: a request that tells nobody is
    a silent hole (reviewer, 6 Dec: an AG request raised the count by zero). The manager is not a
    fallback - the owner holds the power anyway."""
    reviewers = [
        u
        for u in holders_of(P.APPROVALS_DECIDE, entry.branch)
        if u.role.code == RoleCode.INSURANCE_AUDITOR.value and u.pk != requester.pk
    ]
    if not reviewers:
        reviewers = [
            u
            for u in User.objects.filter(is_active=True, role__code=RoleCode.OWNER.value)
            if u.pk != requester.pk
        ]
    notify(
        users=reviewers,
        kind="approval_requested",
        title_ar="طلب موافقة جديد بانتظار ردك",
        body_ar=(
            f"{requester.full_name} طلب موافقة {request.company.name} "
            f"للمريض {entry.patient.full_name} على {entry.procedure_type.name_ar}"
        ),
        object_type="approval",
        object_id=request.pk,
        branch=entry.branch,
    )


@needs_money_edit
@transaction.atomic
def decide_approval(
    *,
    user: User,
    request: ApprovalRequest,
    status: str | None = None,
    approved_percent_bp: int | None = None,
    company_percent_bp: int | None = None,
    insurance_amount_pt: int | None = None,
    total_override_pt: int | None = None,
    reason: str = "",
    ip: str | None = None,
) -> ApprovalRequest:
    """The reviewer answers with the insurance amount (Youssef, 7 Dec).

    He types one figure per procedure: the insurance share. Nothing is frozen at that moment and
    no percentage is written for a new decision. The answer is read off that amount against the
    procedure's price at the moment he answers - 0 is a rejection, the whole price or more is an
    approval, anything between is a partial - and the patient carries the rest, floored at zero,
    computed against whatever the total is when the figure is shown.

    `status`, `company_percent_bp` and `approved_percent_bp` stay for the callers that already
    speak in outcomes and splits; a request that carries a percent is read exactly as it was.
    """
    amount: int | None = None
    override: int | None = None
    if total_override_pt is not None:
        override = int(total_override_pt)
        if override < 0:
            raise ValidationFailed(
                "The total cannot be negative.",
                field_errors={"total_amount": ["Zero or more."]},
                code="bad_total_override",
            )
    if insurance_amount_pt is not None:
        amount = int(insurance_amount_pt)
        if amount < 0:
            raise ValidationFailed(
                "The insurance amount cannot be negative.",
                field_errors={"insurance_amount": ["Zero or more."]},
                code="bad_insurance_amount",
            )
        total = override if override is not None else _gross_today(request.entry)
        status = (
            ApprovalStatus.REJECTED
            if amount == 0
            else ApprovalStatus.APPROVED
            if total > 0 and amount >= total
            else ApprovalStatus.PARTIAL
        )
    if company_percent_bp is not None:
        if not 0 <= company_percent_bp <= 10_000:
            raise ValidationFailed(
                "The company's share is a percent between 0 and 100.",
                field_errors={"company_percent": ["Between 0 and 100."]},
                code="bad_approval_percent",
            )
        approved_percent_bp = company_percent_bp
        status = (
            ApprovalStatus.REJECTED
            if company_percent_bp == 0
            else ApprovalStatus.APPROVED
            if company_percent_bp >= 10_000
            else ApprovalStatus.PARTIAL
        )
    if status is None:
        raise ValidationFailed("Unknown approval decision.", code="bad_approval_status")
    if status not in (
        ApprovalStatus.APPROVED,
        ApprovalStatus.PARTIAL,
        ApprovalStatus.REJECTED,
    ):
        raise ValidationFailed("Unknown approval decision.", code="bad_approval_status")
    request = (
        ApprovalRequest.objects.select_for_update(of=("self",))
        .select_related("entry")
        .filter(pk=request.pk)
        .first()
    )
    if request is None:
        raise NotFoundInBranch("Not found.")
    if request.status != ApprovalStatus.REQUESTED:
        raise InvariantViolation("This request was already answered.", code="approval_answered")
    if status == ApprovalStatus.REJECTED and not reason.strip():
        raise ValidationFailed(
            "A rejection needs the reason the company gave.",
            field_errors={"reason": ["Required."]},
            code="reject_reason_required",
        )
    if status == ApprovalStatus.PARTIAL and approved_percent_bp is None and amount is None:
        raise ValidationFailed(
            "A partial approval needs the percent the company takes.",
            field_errors={"approved_percent": ["Required."]},
            code="approval_percent_required",
        )
    if approved_percent_bp is not None and not 0 <= approved_percent_bp <= 10_000:
        raise ValidationFailed(
            "The approved percent is a percent between 0 and 100.",
            field_errors={"approved_percent": ["Between 0 and 100."]},
            code="bad_approval_percent",
        )
    if (
        status == ApprovalStatus.PARTIAL
        and amount is None
        and not 100 <= (approved_percent_bp or 0) < 10_000
    ):
        raise ValidationFailed(
            "A partial approval is a percent from 1 to 99; 100 is a full approval.",
            field_errors={"approved_percent": ["Between 1 and 99."]},
            code="bad_approval_percent",
        )
    before = request.status
    request.status = status
    request.reason = reason.strip()[:300]
    request.decided_at = timezone.now()
    request.decided_by = user
    request.updated_by = user
    if amount is not None:
        # The insurance amount is the decision: stored exactly as typed, no percentage beside it.
        request.approved_amount_pt = amount
        request.approved_percent_bp = None
        request.total_override_pt = override
    elif status == ApprovalStatus.APPROVED:
        # A full approval is the company carrying the whole gross: the split is the answer, and the
        # card's coverage is not applied on top of it (Youssef, 5 Dec: "يغطي زي ما المراجع بيقول").
        request.approved_percent_bp = approved_percent_bp
        request.approved_amount_pt = None
    elif status == ApprovalStatus.PARTIAL:
        # The percent is the decision; the amount follows the frozen gross at completion.
        request.approved_percent_bp = approved_percent_bp
        request.approved_amount_pt = None
    else:
        request.approved_percent_bp = 0
        request.approved_amount_pt = 0
    entry = request.entry
    if entry.status == ProcedureStatus.COMPLETED and entry.gross_pt is not None:
        # The money is already frozen: it moves in a row beside the snapshot, never inside it.
        share = _apply_late_decision(
            request,
            entry,
            status,
            approved_percent_bp,
            user,
            ip=ip,
            company_share_pt=None if amount is None else min(amount, entry.gross_pt),
        )
        if amount is None:
            request.approved_amount_pt = share
    request.save(
        update_fields=[
            "status",
            "reason",
            "decided_at",
            "decided_by",
            "approved_percent_bp",
            "approved_amount_pt",
            "total_override_pt",
            "updated_by",
            "updated_at",
        ]
    )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=request.entry.branch,
        object_type="insurance.ApprovalRequest",
        object_id=request.pk,
        before={"status": before},
        after={
            "status": status,
            "approved_percent_bp": request.approved_percent_bp,
            "approved_amount_pt": request.approved_amount_pt,
        },
        reason=request.reason,
        ip=ip,
    )
    return request


def _last_answer(entry: ToothEntry) -> ApprovalRequest | None:
    """The last request that still says something.

    A cancelled request says nothing: cancelling a second ask must not erase the rejection or the
    partial decision it was asked after (rule 35)."""
    return (
        ApprovalRequest.objects.filter(entry=entry, is_deleted=False)
        .exclude(status=ApprovalStatus.CANCELED)
        .order_by("-sent_at", "-pk")
        .first()
    )


def claim_status_of(entry: ToothEntry) -> str | None:
    """The colour the chart shows next to the procedure (spec 04): None for a cash patient."""
    if entry.patient.payer_type != "corporate":
        return None
    last = _last_answer(entry)
    return last.status if last is not None else "none"


def prior_approval_for(*, patient_id: int, tooth: str, procedure_type_id: int):
    """The last answered approval for the same procedure on the same tooth (Youssef, 5 Dec).

    A repeat of the same procedure on the same tooth in a later visit needs the company's word
    again. A different procedure on that tooth is none of our business, so the tooth alone is not
    enough to fire it. Only an approval the company actually gave counts: a rejection is not a
    thing to warn about.
    """
    return (
        ApprovalRequest.objects.filter(
            is_deleted=False,
            patient_id=patient_id,
            entry__tooth=tooth,
            entry__procedure_type_id=procedure_type_id,
            status__in=[ApprovalStatus.APPROVED, ApprovalStatus.PARTIAL],
        )
        .select_related("entry")
        .order_by("-decided_at", "-pk")
        .first()
    )


def _gross_today(entry: ToothEntry) -> int:
    """The procedure's whole price: the frozen one once it is completed, else today's list price.

    A planned procedure has no frozen gross yet and the colour still has to say something true
    about the money, so the list price of the day stands in for it.
    """
    if entry.gross_pt is not None:
        return entry.gross_pt
    procedure = entry.procedure_type.billing_procedure
    if procedure is None or entry.doctor_id is None:
        return 0
    # A price-list company is priced from its own list, a percent company and cash from the
    # center's: the same rule completion freezes by, so the figure shown is the figure charged.
    patient = entry.patient
    company = (
        patient.company
        if patient.payer_type == "corporate"
        and patient.company is not None
        and patient.company.kind == CompanyKind.PRICE_LIST
        else None
    )
    try:
        row = price_for(
            procedure,
            entry.branch_id,
            grade_of(entry.doctor_id),
            timezone.localdate(),
            company=company,
        )
    except InvariantViolation:
        return 0
    return row.amount_pt


def claim_band(entry: ToothEntry) -> str | None:
    """The chart's colour, read off the money (Youssef, 7 Dec).

    The decision's own status is not enough: an approval of ninety percent is `approved` and still
    leaves the patient paying a tenth, and the chart must not paint that green. So the colour asks
    what the company actually carries against the procedure's whole price - green only when it
    covers all of it, yellow when the patient carries any share, red on a rejection, blue while the
    request is out and unanswered, and the muted dash when nothing was ever asked.

    None for a cash patient: there is no claim to colour.
    """
    if entry.patient.payer_type != "corporate":
        return None
    last = _last_answer(entry)
    if last is None:
        return "none"
    if last.status == ApprovalStatus.REQUESTED:
        return "waiting"
    if last.status == ApprovalStatus.REJECTED:
        return "rejected"
    total = _gross_today(entry)
    if total <= 0:
        # No price to compare against: the patient may still owe something, so it is not green.
        return "share"
    if last.approved_amount_pt is not None:
        company = last.approved_amount_pt
    elif last.approved_percent_bp is not None:
        company = total * last.approved_percent_bp // 10_000
    else:
        company = total * entry.patient.coverage_percent_bp // 10_000
    return "full" if company >= total else "share"


def coverage_from_approval(entry: ToothEntry, card_coverage: int) -> int:
    """What the company actually carries: the decision wins over the card (rules 34-35).

    The reviewer's percent is the company's share of the gross, full stop. The card's coverage is
    what applies when nobody answered, or when an answer predates the split and carries no percent
    (Youssef, 5 Dec: "الكلمه الاخيره ترجع للمراجع").
    """
    last = _last_answer(entry)
    if last is None:
        return card_coverage
    if last.status == ApprovalStatus.REJECTED:
        return 0
    if last.approved_percent_bp is not None:
        return last.approved_percent_bp
    return card_coverage


def company_share_from_approval(entry: ToothEntry, gross_pt: int, card_coverage_bp: int) -> int:
    """What the company carries, in piasters: the typed amount, or the split, or the card.

    An amount decision (Youssef, 7 Dec) is money already: the company carries it, capped at the
    total, and the patient carries the rest floored at zero. A decision made as a split, and a card
    nobody answered, are still read as a percent of the gross.
    """
    last = _last_answer(entry)
    if last is None:
        return gross_pt * card_coverage_bp // 10_000
    if last.status == ApprovalStatus.REJECTED:
        return 0
    if last.approved_amount_pt is not None:
        return min(last.approved_amount_pt, gross_pt)
    if last.approved_percent_bp is not None:
        return gross_pt * last.approved_percent_bp // 10_000
    return gross_pt * card_coverage_bp // 10_000


def total_override_for(entry: ToothEntry) -> int | None:
    """The one-off total the reviewer set for this procedure, when he set one.

    It prices this instance and nothing else: the settings price is untouched, and the next
    procedure of the same kind comes in at the book price as normal (Youssef, 7 Dec).
    """
    last = _last_answer(entry)
    if last is None or last.status == ApprovalStatus.REJECTED:
        return None
    return last.total_override_pt


def approval_total_pt(entry: ToothEntry) -> int:
    """The total the decision is measured against: the one-off override when he set one."""
    override = total_override_for(entry)
    return override if override is not None else _gross_today(entry)


@transaction.atomic
def cancel_request(*, user: User, request_id: int, ip: str | None = None) -> ApprovalRequest:
    """Take a request back while the company has not answered it (rule 35).

    Without this a procedure would wait on a company that never answers, and could not be
    completed: the freeze refuses a procedure whose approval is still open."""
    request = (
        ApprovalRequest.objects.select_for_update(of=("self",))
        .select_related("entry")
        .filter(pk=request_id, is_deleted=False)
        .first()
    )
    if request is None:
        raise NotFoundInBranch("Not found.")
    if request.status != ApprovalStatus.REQUESTED:
        raise InvariantViolation("This request was already answered.", code="approval_answered")
    before = request.status
    request.status = ApprovalStatus.CANCELED
    request.updated_by = user
    request.save(update_fields=["status", "updated_by", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=request.entry.branch,
        object_type="insurance.ApprovalRequest",
        object_id=request.pk,
        before={"status": before},
        after={"status": request.status},
        reason="cancelled by the clinic",
        ip=ip,
    )
    return request


def _apply_late_decision(
    request: ApprovalRequest,
    entry,
    status: str,
    approved_percent_bp: int | None,
    user: User,
    ip: str | None = None,
    company_share_pt: int | None = None,
) -> int:
    """Move the frozen share of a completed procedure when the answer arrives late (rule 35).

    The company's share becomes its coverage of the gross under the decision, and the difference
    against what the entry carries *now* - the freeze plus the adjustments already beside it - goes
    to the patient in an adjustment row. Reading the frozen share alone would count a second
    decision twice. When the procedure is already on an invoice, the share the company gave up is
    billed beside that invoice's line rather than left unrecorded (Youssef, 7 Dec): the line stays
    exactly as it was and the patient owes the difference on their own bill. Returns the company
    share the entry comes to.
    """
    from django.db.models import Sum

    from apps.insurance.models import ClaimBatchStatus, ClaimLine

    line = ClaimLine.objects.filter(entry=entry).select_related("batch").first()
    if line is not None and line.batch.status != ClaimBatchStatus.OPEN:
        raise InvariantViolation(
            "This month's claim was already sent to the company.", code="claim_batch_sent"
        )
    company = request.company
    if company_share_pt is not None:
        # The amount he typed is the share: it is what the patient does not carry.
        company_share = company_share_pt
    else:
        if approved_percent_bp is not None and status != ApprovalStatus.REJECTED:
            # The reviewer's split is the share, whether the answer is full or partial.
            coverage = approved_percent_bp
        elif status == ApprovalStatus.REJECTED:
            coverage = 0
        elif status == ApprovalStatus.PARTIAL:
            coverage = approved_percent_bp or 0
        elif company.kind == CompanyKind.PERCENT:
            coverage = company.share_percent_bp or 0
        else:
            coverage = entry.patient.coverage_percent_bp
        company_share = entry.gross_pt * coverage // 10_000
    carried = entry.company_share_pt + (
        entry.adjustments.aggregate(t=Sum("company_share_delta_pt"))["t"] or 0
    )
    delta = company_share - carried
    invoiced = entry.invoice_line_id is not None
    if invoiced and delta > 0:
        # The company now carries more than the bill says. Handing money back to a patient who may
        # already have paid it is the refund path's job, not a silent edit of a printed bill, so
        # this direction stays refused until that path reaches it.
        raise InvariantViolation(
            "This procedure is billed for less than the company now carries; the patient is owed "
            "the difference, which the refund path handles.",
            code="entry_invoiced_credit_needed",
        )
    if delta:
        EntryAdjustment.objects.create(
            entry=entry,
            approval=request,
            company_share_delta_pt=delta,
            patient_share_delta_pt=-delta,
            reason=request.reason or "قرار الشركة بعد إتمام الإجراء",
            applied_by=user,
            created_by=user,
            updated_by=user,
        )
    if invoiced and delta < 0:
        # The billed line stays exactly as it was; the share the company gave up is a second charge
        # on the patient's own bill (Youssef, 7 Dec).
        from apps.billing.services.completed import charge_moved_to_patient

        charge_moved_to_patient(entry, -delta, actor=user, ip=ip)
    # The month's claim follows the decision while the batch is still open (rule 36).
    from apps.insurance.services.claims import sync_line

    sync_line(entry=entry, user=user)
    return company_share
