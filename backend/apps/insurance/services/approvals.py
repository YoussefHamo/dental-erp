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


def _coverage_bp(entry: ToothEntry) -> int:
    """The company's percentage: its own for a percent company, else the patient's card coverage."""
    company = entry.patient.company
    if company is not None and company.kind == CompanyKind.PERCENT:
        return company.share_percent_bp or 0
    return entry.patient.coverage_percent_bp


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
    standing = _gross_today(request.entry)
    if total_override_pt is not None:
        override = int(total_override_pt)
        if override < 0:
            raise ValidationFailed(
                "The total cannot be negative.",
                field_errors={"total_amount": ["Zero or more."]},
                code="bad_total_override",
            )
        if override == standing:
            # Typing the figure the row already shows is not an edit: nothing is marked overridden.
            override = None
    if insurance_amount_pt is not None:
        amount = int(insurance_amount_pt)
        if amount < 0:
            raise ValidationFailed(
                "The insurance amount cannot be negative.",
                field_errors={"insurance_amount": ["Zero or more."]},
                code="bad_insurance_amount",
            )
        total = override if override is not None else standing
        status = (
            ApprovalStatus.REJECTED
            if amount == 0
            else ApprovalStatus.APPROVED
            if total > 0 and amount >= total
            else ApprovalStatus.PARTIAL
        )
    elif status is None and company_percent_bp is None and approved_percent_bp is None:
        # A total on its own is still a decision (Main, 7 Dec): it prices this procedure and the
        # company's percentage splits it, so a field that was sent is never dropped in silence.
        total = override if override is not None else standing
        amount = min(total * _coverage_bp(request.entry) // 10_000, total)
        # Read off the amount the same way a typed insurance amount is: nothing for the company is
        # a rejection, not a partial. A company at zero percent, or a card that covers nothing,
        # came back partial with its figures right and its band wrong (reviewer, 7 Dec).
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
    # A total that was given is stored whatever else came with it: an answer that names a price
    # must leave that price on the record, not lose it because no share was typed (Main, 7 Dec).
    request.total_override_pt = override
    if amount is not None:
        # The insurance amount is the decision: stored exactly as typed, no percentage beside it.
        request.approved_amount_pt = amount
        request.approved_percent_bp = None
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
            company_share_pt=amount,
            total_pt=override,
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


def _book_price(entry: ToothEntry) -> int:
    """The list price today, whatever the procedure's state: the book, never an override."""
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


def _deltas(entry: ToothEntry) -> tuple[int, int, int]:
    """What the adjustments beside a frozen procedure have moved, per figure (one query)."""
    from django.db.models import Sum

    rows = entry.adjustments.filter(is_deleted=False).aggregate(
        gross=Sum("gross_delta_pt"),
        company=Sum("company_share_delta_pt"),
        patient=Sum("patient_share_delta_pt"),
    )
    return rows["gross"] or 0, rows["company"] or 0, rows["patient"] or 0


def _adjusted(entry: ToothEntry) -> tuple[int, int, int]:
    """A completed procedure's price, company share and patient share as they stand now.

    The frozen snapshot plus the adjustment rows beside it: the one place the money of a completed
    procedure is read, so the card, the bill and the claim cannot be two calculations that happen
    to match.
    """
    gross, company, patient = _deltas(entry)
    return (
        (entry.gross_pt or 0) + gross,
        (entry.company_share_pt or 0) + company,
        (entry.patient_share_pt or 0) + patient,
    )


def _gross_today(entry: ToothEntry) -> int:
    """The procedure's whole price: what it stands at once completed, else today's list price."""
    if entry.gross_pt is not None:
        return _adjusted(entry)[0]
    return _book_price(entry)


def _override_of(answer: ApprovalRequest | None) -> int | None:
    """The one-off total a decision set, when it set one: a rejection sets nothing."""
    if answer is None or answer.status == ApprovalStatus.REJECTED:
        return None
    return answer.total_override_pt


def _company_share_of(entry: ToothEntry, answer: ApprovalRequest | None, total: int) -> int:
    """What the company carries of a planned procedure: the amount, the split, or the card."""
    if answer is None or answer.status in (ApprovalStatus.REQUESTED, ApprovalStatus.REJECTED):
        return 0
    if answer.approved_amount_pt is not None:
        return min(answer.approved_amount_pt, total)
    if answer.approved_percent_bp is not None:
        return total * answer.approved_percent_bp // 10_000
    return total * entry.patient.coverage_percent_bp // 10_000


def _money_from(
    entry: ToothEntry, answer: ApprovalRequest | None, deltas: tuple[int, int, int], price: int
) -> tuple[int, int, int]:
    """(total, company, patient) from an answer and its adjustments already in hand.

    The whole rule in one place: a completed procedure is its frozen snapshot plus the rows beside
    it, a planned one is priced at its override or the book and split the way completion will split
    it. Every caller that already holds the answer and the adjustments comes through here, so the
    chart's colours, the card and the bill cannot drift apart.
    """
    if entry.gross_pt is not None:
        gross_delta, company_delta, patient_delta = deltas
        return (
            entry.gross_pt + gross_delta,
            (entry.company_share_pt or 0) + company_delta,
            (entry.patient_share_pt or 0) + patient_delta,
        )
    override = _override_of(answer)
    total = override if override is not None else price
    company = _company_share_of(entry, answer, total)
    return total, company, total - company


def entry_money(entry: ToothEntry) -> tuple[int, int, int]:
    """(total, company, patient) in piasters, read from the money and never from an override.

    A completed procedure answers with its frozen shares plus its adjustments. A planned one is
    priced at the override or the book and split by the last answer, the way completion will.
    """
    answer = _last_answer(entry)
    if entry.gross_pt is not None:
        return _money_from(entry, answer, _deltas(entry), 0)
    override = _override_of(answer)
    price = 0 if override is not None else _book_price(entry)
    return _money_from(entry, answer, (0, 0, 0), price)


def _band_of(answer: ApprovalRequest | None, total: int, company: int) -> str:
    """The colour the chart paints, read off the money."""
    if answer is None:
        return "none"
    if answer.status == ApprovalStatus.REQUESTED:
        return "waiting"
    if answer.status == ApprovalStatus.REJECTED:
        return "rejected"
    if total <= 0:
        # No price to compare against: the patient may still owe something, so it is not green.
        return "share"
    return "full" if company >= total else "share"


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
    answer = _last_answer(entry)
    total, company, _patient = entry_money(entry)
    return _band_of(answer, total, company)


def _price_key(entry: ToothEntry) -> tuple:
    """What a price depends on, so one chart asks the book once per kind of procedure."""
    patient = entry.patient
    company = patient.company if patient.payer_type == "corporate" else None
    return (
        entry.procedure_type.billing_procedure_id,
        entry.branch_id,
        entry.doctor_id,
        patient.payer_type,
        company.pk if company is not None and company.kind == CompanyKind.PRICE_LIST else None,
    )


def claim_colours(entries) -> dict[int, tuple[str | None, str | None]]:
    """The chart's claim colour for a whole patient at once, in a fixed number of queries.

    The reviewer counted the chart list asking the database about eleven times per procedure once
    the band was added (reviewer, 7 Dec): the last answer twice over, the frozen money, the
    adjustments, the price and the patient. The answers, the adjustments and the prices are
    fetched here in bulk and the same rule is applied to them, so the screen costs the same at
    forty procedures as at one. Returns {entry id: (claim status, claim band)}.
    """
    from django.db.models import Sum

    entries = list(entries)
    if not entries:
        return {}
    ids = [entry.pk for entry in entries]
    answers: dict[int, ApprovalRequest] = {}
    for answer in (
        ApprovalRequest.objects.filter(entry_id__in=ids, is_deleted=False)
        .exclude(status=ApprovalStatus.CANCELED)
        .order_by("entry_id", "-sent_at", "-pk")
    ):
        # Newest first per entry, so the first row seen for an entry is its last answer.
        answers.setdefault(answer.entry_id, answer)
    deltas = {
        row["entry_id"]: (row["gross"] or 0, row["company"] or 0, row["patient"] or 0)
        for row in EntryAdjustment.objects.filter(entry_id__in=ids, is_deleted=False)
        .values("entry_id")
        .annotate(
            gross=Sum("gross_delta_pt"),
            company=Sum("company_share_delta_pt"),
            patient=Sum("patient_share_delta_pt"),
        )
    }
    prices: dict[tuple, int] = {}
    out: dict[int, tuple[str | None, str | None]] = {}
    for entry in entries:
        if entry.patient.payer_type != "corporate":
            out[entry.pk] = (None, None)
            continue
        answer = answers.get(entry.pk)
        if entry.gross_pt is not None:
            total, company, _patient = _money_from(
                entry, answer, deltas.get(entry.pk, (0, 0, 0)), 0
            )
        else:
            key = _price_key(entry)
            if key not in prices:
                prices[key] = _book_price(entry)
            total, company, _patient = _money_from(entry, answer, (0, 0, 0), prices[key])
        out[entry.pk] = (
            answer.status if answer is not None else "none",
            _band_of(answer, total, company),
        )
    return out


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
    if entry.gross_pt is not None:
        return _adjusted(entry)[0]
    override = total_override_for(entry)
    return override if override is not None else _book_price(entry)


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
    total_pt: int | None = None,
) -> int:
    """Move the frozen money of a completed procedure when the answer arrives late (rule 35).

    The company's share becomes its coverage of the price under the decision, and the difference
    against what the entry carries *now* - the freeze plus the adjustments already beside it - goes
    in an adjustment row. Reading the frozen share alone would count a second decision twice.

    When the decision also edits the total (Youssef, 7 Dec), that total is this procedure's price
    from now on: the price, the company's share and the patient's share all move together in one
    row, the patient carrying what the company does not, and the settings price is not touched.
    When the procedure is already on an invoice, the bill is never edited either way. If the patient
    now owes more, that extra is billed beside the invoice's line. If he now owes less, the drop
    comes off his balance and whatever he already handed over beyond it waits as a refund request
    on the refunds screen (rule 14 keeps the payout the owner's action). Returns the company share
    the entry comes to.
    """
    from apps.insurance.models import ClaimBatchStatus, ClaimLine

    line = ClaimLine.objects.filter(entry=entry).select_related("batch").first()
    if line is not None and line.batch.status != ClaimBatchStatus.OPEN:
        raise InvariantViolation(
            "This month's claim was already sent to the company.", code="claim_batch_sent"
        )
    company = request.company
    carried_gross, carried_company, carried_patient = _adjusted(entry)
    gross = total_pt if total_pt is not None else carried_gross
    if company_share_pt is not None:
        # The amount he typed is the share, capped at the price: the patient floors at zero.
        company_share = min(company_share_pt, gross)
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
        company_share = gross * coverage // 10_000
    patient_share = gross - company_share
    company_delta = company_share - carried_company
    patient_delta = patient_share - carried_patient
    gross_delta = gross - carried_gross
    invoiced = entry.invoice_line_id is not None
    if company_delta or patient_delta or gross_delta:
        EntryAdjustment.objects.create(
            entry=entry,
            approval=request,
            company_share_delta_pt=company_delta,
            patient_share_delta_pt=patient_delta,
            gross_delta_pt=gross_delta,
            reason=request.reason or "قرار الشركة بعد إتمام الإجراء",
            applied_by=user,
            created_by=user,
            updated_by=user,
        )
    if invoiced and patient_delta > 0:
        # The billed line stays exactly as it was; what the patient now owes beyond it is a second
        # charge on their own bill (Youssef, 7 Dec).
        from apps.billing.services.completed import charge_moved_to_patient

        charge_moved_to_patient(entry, patient_delta, actor=user, ip=ip)
    if invoiced and patient_delta < 0:
        # The company took back money the issued bill already asks the patient for. The bill is
        # never edited: the adjustment row above is the record, his balance follows it, and money
        # he already handed over goes back through the refund path (rule 14 keeps the payout the
        # owner's action). Refusing the answer left the clinic unable to record money the company
        # had agreed to pay, and the month's claim short with nothing to show for it (Main, 8 Dec).
        _return_to_patient(entry, request=request, user=user, ip=ip)
    # The month's claim follows the decision while the batch is still open (rule 36).
    from apps.insurance.services.claims import sync_line

    sync_line(entry=entry, user=user)
    return company_share


def _invoice_drop_pt(invoice_id: int) -> int:
    """Every drop the late decisions have put beside this bill, added up.

    The bill is never edited, so its own total still asks for the money these rows took off. Read
    the whole set, never just the decision in hand: the answer that finally crosses the line is not
    the one that took the first bite (Main, 8 Dec).
    """
    from django.db.models import Sum

    from apps.insurance.models import EntryAdjustment

    total = (
        EntryAdjustment.objects.filter(
            entry__invoice_line__invoice_id=invoice_id,
            patient_share_delta_pt__lt=0,
            is_deleted=False,
        ).aggregate(t=Sum("patient_share_delta_pt"))["t"]
        or 0
    )
    return -int(total)


def _refund_reason(request: ApprovalRequest) -> str:
    """The reason the refunds screen shows: the company's own words when it gave any."""
    from apps.billing.services.invoices import MIN_REASON

    base = "قرار الشركة بعد إصدار الفاتورة"
    said = (request.reason or "").strip()
    reason = f"{base}: {said}" if said else base
    if len(reason) < MIN_REASON:
        return base
    return reason[:300]


def _return_to_patient(
    entry, *, request: ApprovalRequest, user: User, ip: str | None = None
) -> None:
    """Settle the patient's side of a decision that took money back off an issued bill.

    What he has not paid yet needs no document: his balance counts the adjustment row. Whatever he
    has already handed over beyond what the bill now asks - a payment, or a deposit the bill spent -
    is money the clinic is holding for him, so it goes back. The bill's position is read after every
    drop it carries, not only this decision's, so the answer that finally crosses the line asks for
    all of it. A deposit is released straight back; a payment waits as a request on the refunds
    screen that already exists, with the same audit trail the desk's own ask leaves (rule 14 keeps
    the payout the owner's action).
    """
    from django.db.models import Sum

    from apps.billing.models import AdvanceUse, Payment, PaymentKind, RefundRequest, RefundStatus
    from apps.billing.services.common import paid_toward
    from apps.billing.services.refunds import (
        _snapshot as refund_snapshot,
    )
    from apps.billing.services.refunds import left_to_refund_pt, promised_pt
    from apps.core.models import AuditAction
    from apps.core.services.audit import record_audit

    invoice = entry.invoice_line.invoice
    owed_back = paid_toward(invoice.pk) - max(invoice.total_pt - _invoice_drop_pt(invoice.pk), 0)
    if owed_back <= 0:
        return
    already = (
        RefundRequest.objects.filter(
            invoice=invoice, status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED)
        ).aggregate(t=Sum("amount_pt"))["t"]
        or 0
    )
    left = owed_back - int(already)
    if left <= 0:
        return
    reason = _refund_reason(request)

    # A deposit the bill took is the clinic's to hand straight back: no cash leaves, so it is
    # released first, oldest application first, and only as much as he is owed.
    for use in AdvanceUse.objects.filter(invoice=invoice, is_deleted=False).order_by(
        "used_at", "pk"
    ):
        if left <= 0:
            break
        amount = min(left, use.amount_pt)
        if amount >= use.amount_pt:
            use.delete()
        else:
            use.amount_pt -= amount
            use.updated_by = user
            use.save(update_fields=["amount_pt", "updated_by", "updated_at"])
        left -= amount

    for payment in Payment.objects.filter(invoice=invoice, kind=PaymentKind.PAYMENT).order_by(
        "received_at", "pk"
    ):
        if left <= 0:
            break
        room = left_to_refund_pt(payment)
        if room <= 0:
            continue
        open_row = RefundRequest.objects.filter(
            payment=payment, status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED)
        ).first()
        if open_row is not None:
            # An approved amount is the reviewer's promise, not something this path rewrites; an
            # asked one is raised, because the money it names is still the patient's.
            if open_row.status != RefundStatus.REQUESTED:
                continue
            promised = promised_pt(payment, exclude=open_row)
            top_up = min(left, payment.amount_pt - promised - open_row.amount_pt, room)
            if top_up <= 0:
                continue
            before = refund_snapshot(open_row)
            open_row.amount_pt += top_up
            open_row.reason = reason
            open_row.updated_by = user
            open_row.save(update_fields=["amount_pt", "reason", "updated_by", "updated_at"])
            record_audit(
                action=AuditAction.UPDATE,
                actor=user,
                branch=open_row.branch,
                object_type="refund_request",
                object_id=open_row.pk,
                before=before,
                after=refund_snapshot(open_row),
                reason=reason,
                ip=ip,
            )
            left -= top_up
            continue
        amount = min(left, room)
        row = RefundRequest.objects.create(
            branch=invoice.branch,
            invoice=invoice,
            payment=payment,
            amount_pt=amount,
            reason=reason,
            requested_by=user,
            created_by=user,
        )
        record_audit(
            action=AuditAction.CREATE,
            actor=user,
            branch=row.branch,
            object_type="refund_request",
            object_id=row.pk,
            after=refund_snapshot(row),
            reason=row.reason,
            ip=ip,
        )
        left -= amount
