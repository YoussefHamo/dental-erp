"""Invoicing, payments and shifts. The rules are in docs/MONEY-RULES.md; read them first.

All money is whole piasters (`*_pt`). Totals on an invoice are computed by the service and stored
so a printed number never changes; paid / remaining are derived from the payment rows.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.core.models import BaseModel, BranchScopedModel

EGP_MAX = 10**13  # sanity ceiling in piasters


class DoctorGrade(BaseModel):
    """Spec 04: prices differ by doctor grade. Rows, not an enum, so a new grade is data."""

    code = models.CharField(max_length=20, unique=True)
    name_ar = models.CharField(max_length=60)
    sort = models.PositiveSmallIntegerField(default=0)


class DoctorBilling(BaseModel):
    doctor = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="billing"
    )
    grade = models.ForeignKey(DoctorGrade, on_delete=models.PROTECT, related_name="+")


class Procedure(BaseModel):
    code = models.CharField(max_length=30, unique=True)
    name_ar = models.CharField(max_length=120)
    category = models.CharField(max_length=60, blank=True, default="")
    is_active = models.BooleanField(default=True)


class ProcedurePrice(BaseModel):
    """Effective-dated. Never updated: a change is a new row (MONEY-RULES 4).

    Deliberately NOT a BranchScopedModel, and the exemption is stated here rather than worked
    around: `branch` is nullable and NULL is the center row, the price a branch inherits when it
    has no price of its own (MONEY-RULES 4). A center row belongs to no branch, so it cannot go
    through the branch-scoped manager (which refuses an inactive branch on create) and must stay
    visible to every branch that inherits it. Every read resolves this branch first, then the
    center row (services/pricing.price_for), and the price list API labels which one it showed.
    Writing a center row is the owner's alone; a branch-scoped grant never reaches it.
    """

    procedure = models.ForeignKey(Procedure, on_delete=models.PROTECT, related_name="prices")
    # NULL is the center price: what a branch with no price of its own charges (MONEY-RULES 4).
    branch = models.ForeignKey(
        "core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    grade = models.ForeignKey(DoctorGrade, on_delete=models.PROTECT, related_name="+")
    # NULL is the cash list; a company's own list is the rows that point at it (MONEY-RULES 23).
    company = models.ForeignKey(
        "insurance.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    amount_pt = models.BigIntegerField()
    effective_from = models.DateField()

    class Meta:
        constraints = [
            # Postgres treats NULLs as distinct, so a plain unique on `branch` would let two
            # center rows for one day and grade both insert and the read would pick one at
            # random. Coalesce(branch, 0) gives the center case one identity; branch ids start
            # at 1, so 0 cannot collide with a real branch (MONEY-RULES 4).
            models.UniqueConstraint(
                F("procedure"),
                F("grade"),
                Coalesce(F("branch"), Value(0)),
                F("effective_from"),
                condition=Q(company__isnull=True),
                name="uniq_price_day",
            ),
            models.UniqueConstraint(
                F("procedure"),
                F("grade"),
                Coalesce(F("branch"), Value(0)),
                F("company"),
                F("effective_from"),
                condition=Q(company__isnull=False),
                name="uniq_company_price_day",
            ),
            models.CheckConstraint(condition=Q(amount_pt__gte=0), name="price_not_negative"),
        ]
        indexes = [
            models.Index(fields=["procedure", "branch", "grade", "company", "-effective_from"])
        ]


class BillingSettings(BaseModel):
    """Center-wide numbers that are settings, not code (spec 05)."""

    center = models.OneToOneField("core.Center", on_delete=models.PROTECT, related_name="+")
    # Largest discount, as basis points of gross (1000 = 10%), a manager may give. Above it: owner.
    manager_discount_limit_bp = models.PositiveIntegerField(default=1000)


class InvoiceStatus(models.TextChoices):
    DRAFT = "draft", "مسودة"
    ISSUED = "issued", "صادرة"
    VOID = "void", "ملغاة"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "كاش"
    CARD = "card", "فيزا"
    VODAFONE_CASH = "vodafone_cash", "فودافون كاش"
    INSTAPAY = "instapay", "إنستاباي"
    ORANGE_CASH = "orange_cash", "أورنج كاش"


class PaymentKind(models.TextChoices):
    PAYMENT = "payment", "دفعة"
    REFUND = "refund", "استرداد"


class Shift(BranchScopedModel):
    """One cashier's drawer in one branch, from open to close (spec 06 step 5)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    opened_at = models.DateTimeField()
    opening_float_pt = models.BigIntegerField(default=0)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Written at close and never again:
    expected_cash_pt = models.BigIntegerField(null=True, blank=True)
    counted_cash_pt = models.BigIntegerField(null=True, blank=True)
    variance_pt = models.BigIntegerField(null=True, blank=True)
    totals = models.JSONField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # Why the counted cash differs from the expected cash, when it does (MONEY-RULES 18).
    review_note = models.CharField(max_length=500, blank=True, default="")
    # The counter this person is sitting at for this shift, when the branch has counters. Nullable:
    # every shift opened before counters existed has none, and a person with no shift open at all
    # still gets a working day view. Display only - it never restricts what can be booked.
    counter = models.ForeignKey(
        "appointments.Counter", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "branch"],
                condition=Q(closed_at__isnull=True),
                name="one_open_shift_per_user_branch",
            ),
            models.CheckConstraint(condition=Q(opening_float_pt__gte=0), name="float_not_negative"),
        ]


class InvoiceCounter(models.Model):
    """Per-branch invoice sequence, incremented under a row lock."""

    branch = models.OneToOneField("core.Branch", on_delete=models.PROTECT, related_name="+")
    last = models.PositiveBigIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.branch_id}:{self.last}"


class Invoice(BranchScopedModel):
    # Assigned at issue, never before: a draft has no number, so a discarded draft leaves no gap.
    number = models.CharField(max_length=24, unique=True, null=True, blank=True)
    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    appointment = models.ForeignKey(
        "appointments.Appointment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    # A bill a completion issued has no drawer yet: it is the branch's until someone takes
    # money on it, and that drawer stamps itself on it then (Youssef, 6 Dec). The shift is the
    # drawer where the bill was first collected, not a claim on it: any cashier with an open
    # drawer can take a payment, and that money lands in their own shift (MONEY-RULES 13).
    shift = models.ForeignKey(
        Shift, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices"
    )
    status = models.CharField(
        max_length=8, choices=InvoiceStatus.choices, default=InvoiceStatus.DRAFT, db_index=True
    )
    invoice_date = models.DateField()
    notes = models.CharField(max_length=500, blank=True, default="")
    # Who pays, copied from the patient when the draft is made and never read from the patient
    # again (MONEY-RULES 24). A corporate invoice is priced from this company's list only.
    payer_type = models.CharField(max_length=9, default="cash")
    company = models.ForeignKey(
        "insurance.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    medical_card_number = models.CharField(max_length=30, blank=True, default="")
    # Server-computed, rewritten only while the invoice is a draft (MONEY-RULES 3).
    gross_pt = models.BigIntegerField(default=0)
    invoice_discount_pt = models.BigIntegerField(default=0)
    discount_pt = models.BigIntegerField(default=0)
    total_pt = models.BigIntegerField(default=0)
    discount_reason = models.CharField(max_length=300, blank=True, default="")
    issued_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(gross_pt__gte=0, invoice_discount_pt__gte=0, total_pt__gte=0)
                & Q(discount_pt__lte=F("gross_pt")),
                name="invoice_amounts_sane",
            ),
        ]
        indexes = [models.Index(fields=["branch", "-invoice_date"], name="inv_branch_date")]


class LineKind(models.TextChoices):
    CHARGE = "charge", "خدمة"
    REVERSAL = "reversal", "تراجع"


class InvoiceLine(BaseModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="lines")
    position = models.PositiveSmallIntegerField()
    procedure = models.ForeignKey(Procedure, on_delete=models.PROTECT, related_name="+")
    name_ar = models.CharField(
        max_length=120
    )  # snapshot: a rename must not change a printed invoice
    tooth = models.CharField(max_length=4, blank=True, default="")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    price = models.ForeignKey(ProcedurePrice, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price_pt = models.BigIntegerField()
    discount_pt = models.BigIntegerField(default=0)
    discount_reason = models.CharField(max_length=300, blank=True, default="")
    total_pt = models.BigIntegerField()
    # MONEY-RULES 37: undoing a completed procedure writes a line of kind reversal beside the
    # charge, at the charge's own frozen price. The sign comes from kind, so no negative amount
    # is ever stored (rule 1). The charge is never edited and never deleted.
    kind = models.CharField(max_length=8, choices=LineKind.choices, default=LineKind.CHARGE)
    reversal_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    # The open shift that carried the undo. A closed shift's snapshot is never rewritten. Null
    # only when the undo moved no money: an issued bill that took no payment and no deposit has
    # nothing to hand back, so its reversal belongs to no drawer (rule 37, parent 7 Dec).
    reversal_shift = models.ForeignKey(
        Shift, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invoice", "position"], name="uniq_line_position"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="line_quantity_positive"),
            models.CheckConstraint(
                condition=Q(discount_pt__gte=0) & Q(total_pt__gte=0), name="line_amounts_sane"
            ),
            models.CheckConstraint(
                condition=Q(kind="charge", reversal_of__isnull=True, reversal_shift__isnull=True)
                | Q(kind="reversal", reversal_of__isnull=False),
                name="reversal_points_at_a_line",
            ),
            # A charge is reversed at most once: a second undo of the same procedure would
            # otherwise take the same money off twice.
            models.UniqueConstraint(
                fields=["reversal_of"],
                condition=Q(kind="reversal", is_deleted=False),
                name="one_reversal_per_line",
            ),
        ]


class Payment(BranchScopedModel):
    """A payment or a refund. Immutable once written (MONEY-RULES 12)."""

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=8, choices=PaymentKind.choices, default=PaymentKind.PAYMENT)
    method = models.CharField(max_length=14, choices=PaymentMethod.choices)
    amount_pt = models.BigIntegerField()  # always positive; `kind` gives the sign
    reference = models.CharField(max_length=80, blank=True, default="")
    payer_name = models.CharField(max_length=120, blank=True, default="")
    note = models.CharField(max_length=300, blank=True, default="")
    refund_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="refunds"
    )
    reason = models.CharField(max_length=300, blank=True, default="")
    late_collection = models.BooleanField(default=False)
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="payment_amount_positive"),
            models.CheckConstraint(
                condition=Q(kind="payment", refund_of__isnull=True)
                | Q(kind="refund", refund_of__isnull=False),
                name="refund_points_at_a_payment",
            ),
        ]
        indexes = [models.Index(fields=["shift", "kind"], name="pay_shift_kind")]


class Advance(BranchScopedModel):
    """Money a patient leaves before there is an invoice: a deposit (MONEY-RULES 27-30).

    It is not a payment, because there is no invoice yet. When the first invoice is issued it is
    applied to it in the order the deposits were taken, and the invoice counts it as received.
    """

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="advances"
    )
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="advances")
    method = models.CharField(max_length=14, choices=PaymentMethod.choices)
    amount_pt = models.BigIntegerField()
    reference = models.CharField(max_length=80, blank=True, default="")
    note = models.CharField(max_length=300, blank=True, default="")
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="advance_positive"),
        ]


class AdvanceUse(BaseModel):
    """One invoice taking part of one deposit (MONEY-RULES 31).

    A row per application, never a single "applied" number on the deposit: a deposit can be split
    over several invoices, and a voided invoice deletes only its own rows, so the rest stays where
    it belongs instead of being stranded or double-spent.
    """

    advance = models.ForeignKey(Advance, on_delete=models.PROTECT, related_name="uses")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="advance_uses")
    amount_pt = models.BigIntegerField()
    used_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="advance_use_positive"),
        ]


class InstallmentPlan(BaseModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="plans")
    baseline_paid_pt = models.BigIntegerField()  # net paid when the plan was made
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["invoice"], condition=Q(is_active=True), name="one_active_plan"
            ),
        ]


class Installment(BaseModel):
    plan = models.ForeignKey(InstallmentPlan, on_delete=models.PROTECT, related_name="parts")
    position = models.PositiveSmallIntegerField()
    due_date = models.DateField()
    amount_pt = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["plan", "position"], name="uniq_part_position"),
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="part_amount_positive"),
        ]


class PatientCredit(BranchScopedModel):
    """Money the clinic holds for the patient after an undo dropped an issued invoice below what
    it had already received (MONEY-RULES 37).

    It is not a refund: nothing leaves the till, and a refund stays the owner's separate action
    under rule 14. The next invoice issued takes it, oldest first (`CreditUse`); what is left sits
    against the patient's balance (rule 32) and can be asked back at any time through the refund
    ask on the payments it came from."""

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="credits"
    )
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="credits")
    amount_pt = models.BigIntegerField()
    reason = models.CharField(max_length=300, blank=True, default="")
    # The open shift the undo belonged to, never the shift that took the payment.
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="credits")
    undo_request = models.ForeignKey(
        "chart.UndoRequest", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="credit_amount_positive"),
        ]


class CreditUse(BaseModel):
    """One invoice taking part of one patient credit (MONEY-RULES 37, Youssef 9 Dec).

    The credit is deducted from the next invoice the moment it is issued, and the rest stays on
    the patient. A row per application, the way `AdvanceUse` works for a deposit, so what is left
    of a credit is always its amount less its applications, and the invoice prints each row as its
    own line. No cash moves: the money is already in the drawer of the shift that took it.
    """

    credit = models.ForeignKey(PatientCredit, on_delete=models.PROTECT, related_name="uses")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="credit_uses")
    amount_pt = models.BigIntegerField()
    used_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_pt__gt=0), name="credit_use_positive"),
        ]


class RefundStatus(models.TextChoices):
    REQUESTED = "requested", "بانتظار الموافقة"
    APPROVED = "approved", "موافق عليه"
    REJECTED = "rejected", "مرفوض"
    PAID = "paid", "مصروف"
    CANCELED = "canceled", "ملغي"


class RefundRequest(BranchScopedModel):
    """Asking to give a payment back, and the reviewer's answer (MONEY-RULES 14, 39).

    Two people and two steps: the desk asks, مراجع الشركات approves, the desk pays out. No refund
    row is written without an approved request behind it, and the approver never pays out their own
    approval - `approved` is a promise the clinic made, not money that moved, so it stays visible on
    the invoice and on the patient's file until it is paid or canceled.
    """

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="refund_requests")
    # The payment being given back. A refund never points at a refund (rule 14).
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refund_requests")
    status = models.CharField(
        max_length=9, choices=RefundStatus.choices, default=RefundStatus.REQUESTED, db_index=True
    )
    amount_pt = models.BigIntegerField()  # the amount asked for, and the amount approved
    reason = models.CharField(max_length=300)  # the requester's, required
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    requested_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True, default="")
    # The refund row this request became. Written once, in the payer's open shift.
    paid_payment = models.OneToOneField(
        Payment, null=True, blank=True, on_delete=models.PROTECT, related_name="refund_request"
    )
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    # The signed voucher is the record; this says the paper came out of the printer, and how often.
    # The first print and the last print are kept apart: a reprint names the person who pulled that
    # copy, and that is not the person who printed the original (reviewer, 6 Dec).
    voucher_first_printed_at = models.DateTimeField(null=True, blank=True)
    voucher_first_printed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    voucher_last_printed_at = models.DateTimeField(null=True, blank=True)
    voucher_last_printed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    voucher_print_count = models.PositiveSmallIntegerField(default=0)
    canceled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    canceled_at = models.DateTimeField(null=True, blank=True)
    cancel_note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["-requested_at", "-pk"]
        indexes = [
            models.Index(fields=["status", "requested_at"], name="refund_status_at"),
            models.Index(fields=["payment", "status"], name="refund_payment_status"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_pt__gt=0), name="refund_request_amount_positive"
            ),
            # One open ask per payment: a second one would ask the same question twice, and two
            # approvals could pay the same money out twice.
            models.UniqueConstraint(
                fields=["payment"],
                condition=models.Q(status__in=["requested", "approved"], is_deleted=False),
                name="uniq_open_refund_request",
            ),
            # A paid request names the row it wrote; an unpaid one names nothing.
            models.CheckConstraint(
                condition=Q(status="paid", paid_payment__isnull=False)
                | (~Q(status="paid") & Q(paid_payment__isnull=True)),
                name="refund_paid_has_its_row",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.payment_id}: {self.status}"
