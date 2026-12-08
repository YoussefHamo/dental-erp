from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.billing.api.serializers import EgpField
from apps.core.api.base import StrictSerializer
from apps.core.errors import ValidationFailed
from apps.core.permissions_registry import P
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    ClaimBatch,
    ClaimLineStatus,
    Company,
    CompanyKind,
    PayerKind,
)


class CompanyCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120)
    kind = serializers.ChoiceField(choices=CompanyKind.choices, default=CompanyKind.PRICE_LIST)
    # Required on create (reviewer, 7 Dec): a payer is either an insurance company or a corporate
    # with a transfer letter, and a default would label it one of the two with nobody choosing.
    payer_kind = serializers.ChoiceField(choices=PayerKind.choices)
    share_percent = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True, default=None
    )
    is_active = serializers.BooleanField(required=False, default=True)
    contract_start = serializers.DateField(required=False, allow_null=True, default=None)
    contract_end = serializers.DateField(required=False, allow_null=True, default=None)
    contact = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class CompanyUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120, required=False)
    kind = serializers.ChoiceField(choices=CompanyKind.choices, required=False)
    payer_kind = serializers.ChoiceField(choices=PayerKind.choices, required=False)
    share_percent = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True
    )
    is_active = serializers.BooleanField(required=False)
    contract_start = serializers.DateField(required=False, allow_null=True)
    contract_end = serializers.DateField(required=False, allow_null=True)
    contact = serializers.CharField(max_length=300, required=False, allow_blank=True)


class CompanyPriceSerializer(StrictSerializer):
    procedure = serializers.IntegerField()
    # Omitted or null writes the center row of this company's list, which every branch without
    # its own company price inherits (MONEY-RULES 23).
    branch = serializers.IntegerField(required=False, allow_null=True, default=None)
    grade = serializers.CharField(max_length=20)
    amount = EgpField()
    effective_from = serializers.DateField()


def percent_to_bp(value) -> int | None:
    """The API speaks percent ("20.00"); the model stores basis points (2000)."""
    if value is None:
        return None
    return int((value * 100).to_integral_value())


def bp_to_percent(bp: int | None) -> str | None:
    if bp is None:
        return None
    return f"{bp // 100}.{bp % 100:02d}"


def percent_fields(validated: dict) -> dict:
    """The API speaks percent, the model stores basis points; a price-list company keeps none."""
    values = dict(validated)
    if "share_percent" in values:
        values["share_percent_bp"] = percent_to_bp(values.pop("share_percent"))
    if values.get("kind") == CompanyKind.PRICE_LIST:
        values["share_percent_bp"] = None
    return values


def company_out(c: Company, user) -> dict:
    """Full record for companies.read; id, name and active flag only for the registration picker
    (companies.pick), so reception never reads contact or contract terms."""
    # The kind is not contract data: reception needs it to know whether the card carries a percent.
    row = {"id": c.pk, "name": c.name, "is_active": c.is_active, "kind": c.kind}
    if user.has_permission_code(P.COMPANIES_READ):
        row |= {
            "payer_kind": c.payer_kind,
            "share_percent": bp_to_percent(c.share_percent_bp),
            "contract_start": c.contract_start.isoformat() if c.contract_start else None,
            "contract_end": c.contract_end.isoformat() if c.contract_end else None,
            "contact": c.contact,
        }
    return row


class CoverageRuleSerializer(StrictSerializer):
    """One rule: a procedure code, or blank for the blanket rule over every code."""

    procedure_code = serializers.CharField(
        max_length=30, required=False, allow_blank=True, default=""
    )
    is_covered = serializers.BooleanField(required=False, default=True)
    # A prefill for the reviewer's insurance amount, never a percentage anyone edits as one.
    share_percent = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True, default=None
    )

    def validate_share_percent(self, value):
        """A share is a percent of the price, so it lives between 0 and 100.

        The model keeps it in basis points and its check constraint would answer a value outside
        that range with an integrity error, which reaches the desk as a 500; this is a 400 that
        names the field instead.
        """
        if value is not None and not (Decimal("0") <= value <= Decimal("100")):
            raise serializers.ValidationError("The share must be between 0% and 100%.")
        return value


class CoverageSetSerializer(StrictSerializer):
    rules = CoverageRuleSerializer(many=True)


def coverage_out(row) -> dict:
    return {
        "procedure_code": row.procedure_code,
        "is_covered": row.is_covered,
        "share_percent": bp_to_percent(row.share_percent_bp),
    }


class ApprovalRequestSerializer(StrictSerializer):
    """Asking the company: a reason is required only when asking again after a rejection."""

    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class ApprovalDecisionSerializer(StrictSerializer):
    # The reviewer's two figures for this procedure (Youssef, 7 Dec): the insurance share he types
    # and, when he wants one, a one-off total for this instance. The percent fields stay for the
    # callers that already speak in splits.
    insurance_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, default=None
    )
    total_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, default=None
    )
    # The split is the decision (Youssef, 5 Dec); `status` stays for callers that speak in outcomes.
    status = serializers.ChoiceField(
        choices=[
            ApprovalStatus.APPROVED,
            ApprovalStatus.PARTIAL,
            ApprovalStatus.REJECTED,
        ],
        required=False,
        default=None,
    )
    company_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, default=None
    )

    def validate(self, attrs):
        # The split is the decision, so a caller may send it alone. Sending both and disagreeing is
        # a contradiction, not a preference: the split must not quietly overrule the outcome.
        status = attrs.get("status")
        percent = attrs.get("company_percent")
        if status is not None and percent is not None:
            bp = int(round(float(percent) * 100))
            derived = (
                ApprovalStatus.REJECTED
                if bp == 0
                else ApprovalStatus.APPROVED
                if bp >= 10_000
                else ApprovalStatus.PARTIAL
            )
            if status != derived:
                raise ValidationFailed(
                    "الرد والنسبة مش متطابقين.",
                    field_errors={"status": ["Contradicts the split."]},
                    code="approval_status_contradicts_split",
                )
        return attrs

    approved_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, default=None
    )
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


def _own_share(request: ApprovalRequest, total: int) -> int:
    """What this request itself gave of the price, a money answer or a percent answer alike.

    An older request shows its own figure against the same total. A percent answer leaves
    `approved_amount_pt` null, and reading that field alone showed 0.00 approved with the whole
    price on the patient for a company that had answered 60% (reviewer, 8 Dec): the row read
    nothing where the request had given a share of the price. A rejection gives nothing, whatever
    its percent says.
    """
    if request.status == ApprovalStatus.REJECTED:
        return 0
    if request.approved_amount_pt is not None:
        return min(request.approved_amount_pt, total)
    if request.approved_percent_bp is not None:
        return total * request.approved_percent_bp // 10_000
    return 0


def approval_out(request: ApprovalRequest) -> dict:
    from apps.billing.money import fmt_egp
    from apps.insurance.services.approvals import _book_price, _last_answer, entry_money

    # The card reads the same money the bill and the claim read, never the override: for the
    # procedure's latest answer that is the entry's own figures, and an older request shows what
    # it itself gave against the same total.
    total, company_pt, patient_pt = entry_money(request.entry)
    last = _last_answer(request.entry)
    if last is None or last.pk != request.pk:
        company_pt = _own_share(request, total)
        patient_pt = total - company_pt
    # An override equal to the book price is a plain total: nothing is marked.
    override = request.total_override_pt
    overridden = override is not None and override != _book_price(request.entry)

    return {
        "id": request.pk,
        "entry": request.entry_id,
        "patient": request.patient_id,
        # The approvals screen reads a row without asking for the patient and the entry again.
        "patient_name": request.patient.full_name,
        "tooth": request.entry.tooth,
        "procedure": request.entry.procedure_type.name_ar,
        "company": {"id": request.company_id, "name": request.company.name},
        # What the card says, so the reviewer can overrule a number he can see (Main, 5 Dec).
        "coverage_percent": bp_to_percent(request.patient.coverage_percent_bp),
        "medical_card_number": request.patient.medical_card_number,
        "status": request.status,
        "requested_amount": fmt_egp(request.requested_amount_pt),
        "approved_percent": bp_to_percent(request.approved_percent_bp),
        "approved_amount": None
        if request.approved_amount_pt is None
        else fmt_egp(request.approved_amount_pt),
        # The three figures the row shows (Youssef, 7 Dec): the total, what the company carries and
        # what the patient carries. `total_overridden` says the total is a one-off for this
        # procedure, not the book price, so nobody mistakes one for the other.
        "total_amount": fmt_egp(total),
        "total_overridden": overridden,
        "company_amount": fmt_egp(company_pt),
        "patient_amount": fmt_egp(patient_pt),
        "reason": request.reason,
        # A reversal that landed after the line went to the company: the report and the company
        # screen show it instead of the chart path quietly disagreeing with the paper.
        "reversed_after_sent": request.reversed_after_sent,
        "sent_at": request.sent_at.isoformat(),
        "decided_at": request.decided_at.isoformat() if request.decided_at else None,
        "decided_by": None
        if request.decided_by_id is None
        else {"id": request.decided_by_id, "full_name": request.decided_by.full_name},
        "reask_reason": request.reask_reason,
        "previous_rejection": _previous_rejection(request),
    }


def _previous_rejection(request: ApprovalRequest) -> dict | None:
    """The rejection this request answers, so the second ask shows why the first failed."""
    row = (
        ApprovalRequest.objects.filter(
            entry_id=request.entry_id,
            status=ApprovalStatus.REJECTED,
            is_deleted=False,
            pk__lt=request.pk,
        )
        .order_by("-pk")
        .first()
    )
    if row is None:
        return None
    return {
        "reason": row.reason,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
    }


class ClaimBatchCreateSerializer(StrictSerializer):
    company = serializers.IntegerField()
    month = serializers.DateField()


class ClaimBatchSettleSerializer(StrictSerializer):
    paid = EgpField()
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class ClaimLineSettleSerializer(StrictSerializer):
    """The payer's answer on one line (Youssef, 7 Dec): paid, paid less, or rejected."""

    status = serializers.ChoiceField(choices=ClaimLineStatus.choices)
    paid = EgpField(required=False)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


def claim_line_out(line) -> dict:
    from apps.billing.money import fmt_egp
    from apps.insurance.services.approvals import claim_status_of

    entry = line.entry
    return {
        "id": line.pk,
        "entry": entry.pk,
        "patient": {"id": entry.patient_id, "full_name": entry.patient.full_name},
        "tooth": entry.tooth,
        "procedure": entry.procedure_type.name_ar,
        "amount": fmt_egp(line.amount_pt),
        "claim_status": claim_status_of(entry),
        "status": line.status,
        "settled": fmt_egp(line.settled_pt),
        "reason": line.reason,
    }


def claim_batch_out(batch: ClaimBatch, *, line_count: int | None = None) -> dict:
    from apps.billing.money import fmt_egp

    return {
        "id": batch.pk,
        "company": {"id": batch.company_id, "name": batch.company.name},
        "month": batch.month.isoformat(),
        "status": batch.status,
        "claimed": fmt_egp(batch.claimed_pt),
        "paid": fmt_egp(batch.paid_pt),
        "lines_count": batch.lines.count() if line_count is None else line_count,
        "submitted_at": batch.submitted_at.isoformat() if batch.submitted_at else None,
        "settled_at": batch.settled_at.isoformat() if batch.settled_at else None,
        "notes": batch.notes,
    }
