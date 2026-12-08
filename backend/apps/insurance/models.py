"""Contracted companies (spec 04 "التأمين والشركات المتعاقدة"). A company's price list is rows of
billing.ProcedurePrice that point at it; there is no second price table (MONEY-RULES 23)."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.models import BaseModel


class CompanyKind(models.TextChoices):
    """A company is exactly one kind (Youssef, voice 58900725)."""

    PERCENT = "percent", "نسبة من سعر المركز"
    PRICE_LIST = "price_list", "قائمة أسعار خاصة"


class PayerKind(models.TextChoices):
    """Who the payer is (Youssef, 7 Dec). `kind` above says how its share is priced, which is a
    different question: an insurance company and a corporate with a transfer letter can both be
    priced from a percent or from their own list."""

    INSURANCE = "insurance", "تأمين"
    CORPORATE = "corporate", "شركة بخطاب تحويل"


class Company(BaseModel):
    name = models.CharField(max_length=120)
    # Percent companies take a share of the center price and have no price list of their own;
    # price-list companies are priced from their own rows. Never both.
    kind = models.CharField(
        max_length=10, choices=CompanyKind.choices, default=CompanyKind.PRICE_LIST
    )
    # Who pays, not how the share is priced. Every company that existed before this field was
    # contracted the same way, so corporate is the default and the data migration says so.
    payer_kind = models.CharField(
        max_length=10, choices=PayerKind.choices, default=PayerKind.CORPORATE
    )
    # Basis points of the center price a percent company carries: 2000 = 20%.
    share_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    contract_start = models.DateField(null=True, blank=True)
    contract_end = models.DateField(null=True, blank=True)
    contact = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"), condition=Q(is_deleted=False), name="uniq_live_company_name"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        kind="percent",
                        share_percent_bp__isnull=False,
                        share_percent_bp__gte=1,
                        share_percent_bp__lte=10000,
                    )
                    | Q(kind="price_list", share_percent_bp__isnull=True)
                ),
                name="company_kind_fields",
            ),
            models.CheckConstraint(
                condition=Q(contract_start__isnull=True)
                | Q(contract_end__isnull=True)
                | Q(contract_end__gte=F("contract_start")),
                name="company_contract_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ApprovalStatus(models.TextChoices):
    """Spec 04: blue sent and waiting, yellow partial, green approved, red rejected."""

    REQUESTED = "requested", "مرسلة"
    APPROVED = "approved", "موافق"
    PARTIAL = "partial", "موافقة جزئية"
    REJECTED = "rejected", "مرفوضة"
    CANCELED = "canceled", "ملغاة"  # taken back before the company answered


class ApprovalRequest(BaseModel):
    """One approval request for one planned procedure (slice 5).

    Reception starts it at planning; the company reviewer decides. The entry's claim colour comes
    from the decision, and the freeze reads it: a rejected procedure is carried by the patient.
    """

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="approval_requests"
    )
    entry = models.ForeignKey(
        "chart.ToothEntry", on_delete=models.PROTECT, related_name="approval_requests"
    )
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=ApprovalStatus.choices, default=ApprovalStatus.REQUESTED
    )
    # What the company is expected to carry at the prices of the day; 0 while no price applies yet.
    requested_amount_pt = models.BigIntegerField(default=0)
    # The decision: the percent of the gross the company takes and the amount it comes to.
    approved_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    approved_amount_pt = models.BigIntegerField(null=True, blank=True)
    # The total he set for this one procedure, when he set one (Youssef, 7 Dec). A one-off for this
    # instance, never a price change: the settings price stays exactly as it is, and the next
    # procedure of the same kind comes in at the book price as normal.
    total_override_pt = models.BigIntegerField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, default="")
    # Why the company is being asked again after a rejection (MONEY-RULES 35).
    reask_reason = models.CharField(max_length=300, blank=True, default="")
    sent_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # The un-complete that took this procedure off the account (Youssef, 7 Dec). The row stays for
    # the record; the approvals report leaves a reversed one out.
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # The reversal happened after the line had already gone to the company (the owner's path: he
    # may reverse a sent claim). Such a row stays in the report, flagged, because the chart and the
    # company's paper now disagree and the paper has to show it (Youssef, 7 Dec).
    reversed_after_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-sent_at", "-pk"]
        constraints = [
            # One open request per procedure: a second one would ask the same company twice.
            models.UniqueConstraint(
                fields=["entry"],
                condition=Q(status="requested", is_deleted=False),
                name="uniq_open_approval",
            ),
            models.CheckConstraint(
                condition=Q(approved_percent_bp__isnull=True) | Q(approved_percent_bp__lte=10_000),
                name="approval_percent_is_a_percent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_id}: {self.status}"


class EntryAdjustment(BaseModel):
    """A decision that lands after the procedure was completed (MONEY-RULES 35).

    The frozen snapshot is never rewritten; the money moves in a row beside it, and the balance and
    the invoice read snapshot plus adjustments. The two deltas cancel out: what the company gives up
    the patient carries.
    """

    entry = models.ForeignKey(
        "chart.ToothEntry", on_delete=models.PROTECT, related_name="adjustments"
    )
    approval = models.ForeignKey(
        ApprovalRequest, null=True, blank=True, on_delete=models.PROTECT, related_name="adjustments"
    )
    # The claim line whose answer moved this money, when that is where it came from. One row per
    # line is a database rule, not a check in a service: a line answered twice, or a batch
    # reconciled on top of an answered line, cannot charge the patient a second time
    # (قرار تنفيذي، 8 Dec).
    claim_line = models.OneToOneField(
        "insurance.ClaimLine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="adjustment",
    )
    # The bill line this decision put on the patient, when it moved more onto them than the issued
    # bill already asked for. The pointer is how the undo finds the charge again; the audit row
    # stays the record of it, never the index (قرار تنفيذي، 8 Dec).
    charge_invoice_line = models.ForeignKey(
        "billing.InvoiceLine", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    company_share_delta_pt = models.BigIntegerField()
    patient_share_delta_pt = models.BigIntegerField()
    # A late answer that also edits the total moves the procedure's whole price: the two shares then
    # add up to this instead of to zero (Youssef, 7 Dec). Zero for every row that only re-split.
    gross_delta_pt = models.BigIntegerField(default=0)
    reason = models.CharField(max_length=300, blank=True, default="")
    applied_at = models.DateTimeField(default=timezone.now)
    applied_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-applied_at", "-pk"]
        constraints = [
            # The two shares move the price by exactly what the row says it moved: nothing when the
            # money only changes hands between company and patient, the difference when the total
            # itself was edited.
            models.CheckConstraint(
                condition=Q(
                    company_share_delta_pt=models.F("gross_delta_pt")
                    - models.F("patient_share_delta_pt")
                ),
                name="adjustment_shares_add_up_to_the_price_change",
            ),
        ]


class ClaimBatchStatus(models.TextChoices):
    """What became of one pull of claims: open, sent, paid, paid less, or late.

    Not a month and not a cadence: the pull is the reviewer's, made whenever he makes it (نقطة 10
    في النموذج المعتمد). `late` means the company answered with nothing, not that a month passed."""

    OPEN = "open", "مفتوحة"
    SUBMITTED = "submitted", "مرسلة"
    PAID = "paid", "مدفوعة"
    PARTIAL = "partial", "جزئية"
    LATE = "late", "متأخرة"


class ClaimBatch(BaseModel):
    """One pull of claims to one company (MONEY-RULES 36).

    The batch is the company's side of the money: the share it carries on every decided procedure
    it holds. A rejected procedure never enters it. Settlement - paid, partial or late - is tracked
    here, not as a colour on the procedure.

    `month` is a label on the pull so the reports can group it, never a cadence: nothing in the
    system may open a batch because a month turned over, and the reviewer pulls whenever he wants
    (نقطة 10 في النموذج المعتمد، قرار تنفيذي في 8 ديسمبر)."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="claim_batches")
    # The first day of the month the procedures were completed in.
    month = models.DateField()
    status = models.CharField(
        max_length=9, choices=ClaimBatchStatus.choices, default=ClaimBatchStatus.OPEN
    )
    claimed_pt = models.BigIntegerField(default=0)
    paid_pt = models.BigIntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["-month", "-pk"]
        constraints = [
            # One batch per company per month: a second one would claim the same money twice.
            models.UniqueConstraint(
                fields=["company", "month"],
                condition=Q(is_deleted=False),
                name="uniq_claim_batch",
            ),
            models.CheckConstraint(
                condition=Q(paid_pt__gte=0) & Q(claimed_pt__gte=0),
                name="claim_batch_amounts_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.company_id} {self.month:%Y-%m}: {self.status}"


class ClaimLineStatus(models.TextChoices):
    """What the payer said about one line (Youssef, 7 Dec: the reply comes line by line)."""

    UNSETTLED = "unsettled", "منتظرة رد الشركة"
    PAID = "paid", "مدفوعة"
    SHORT = "short", "مدفوعة أقل"
    REJECTED = "rejected", "مرفوضة"


class ClaimLine(BaseModel):
    """One completed procedure inside a pull of claims (MONEY-RULES 36).

    The amount is the company share as it stands when the batch is built, adjustment rows
    included, so a batch always adds up to what the company owes. The payer answers each line on its
    own - paid, paid less, or rejected with a reason - and the unpaid part of an answered line moves
    to the patient exactly once."""

    batch = models.ForeignKey(ClaimBatch, on_delete=models.CASCADE, related_name="lines")
    entry = models.OneToOneField(
        "chart.ToothEntry", on_delete=models.PROTECT, related_name="claim_line"
    )
    amount_pt = models.BigIntegerField()
    status = models.CharField(
        max_length=9,
        choices=ClaimLineStatus.choices,
        default=ClaimLineStatus.UNSETTLED,
        db_index=True,
    )
    # What the payer actually paid on this line. Equal to amount_pt when paid, zero when rejected.
    settled_pt = models.BigIntegerField(default=0)
    reason = models.CharField(max_length=300, blank=True, default="")
    settled_at = models.DateTimeField(null=True, blank=True)
    settled_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # The extra bill line this answer put on the patient, when the entry was already invoiced: the
    # reversal has to find it again to take it back (قرار تنفيذي، 8 Dec).
    charge_invoice_line = models.ForeignKey(
        "billing.InvoiceLine", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_pt__gte=0), name="claim_line_amount_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(settled_pt__gte=0) & Q(settled_pt__lte=models.F("amount_pt")),
                name="claim_line_settled_within_amount",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_id}: {self.amount_pt}"


class PayerCoverage(BaseModel):
    """Which procedures a payer covers, and the share that pre-fills the insurance amount.

    One row with an empty `procedure_code` is the blanket rule; a row naming a code overrides it
    for that code. `share_percent_bp` is a prefill for the reviewer's insurance amount and nothing
    else: the amount is what counts, and no percentage is ever shown or edited as a percentage
    (Youssef, 7 Dec). A payer with no rows at all states no exclusion, so it covers everything.
    """

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="coverages")
    # Empty is the blanket rule; a code names one procedure (billing.Procedure.code).
    procedure_code = models.CharField(max_length=30, blank=True, default="")
    is_covered = models.BooleanField(default=True)
    share_percent_bp = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["company", "procedure_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "procedure_code"],
                condition=Q(is_deleted=False),
                name="uniq_live_payer_coverage",
            ),
            models.CheckConstraint(
                condition=Q(share_percent_bp__isnull=True)
                | (Q(share_percent_bp__gte=0) & Q(share_percent_bp__lte=10_000)),
                name="payer_coverage_share_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.company_id}:{self.procedure_code or '*'}"
