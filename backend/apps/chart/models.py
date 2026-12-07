"""The dental chart (spec 04, "شارت الأسنان").

A tooth entry is one procedure recorded on one tooth surface. The colour drawn on the chart is
always the colour of the procedure type, never of the status: planned draws a dashed outline,
completed draws a solid fill (spec 04). Money, the treatment plan and the visit are not on this
model yet; they arrive with the slices that own them.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import BaseModel, BranchScopedModel


class Dentition(models.TextChoices):
    PERMANENT = "permanent", "دائمة"
    PRIMARY = "primary", "لبني"


class ProcedureStatus(models.TextChoices):
    PLANNED = "planned", "مخطط"
    IN_PROGRESS = "in_progress", "جاري"
    COMPLETED = "completed", "مكتمل"
    COMPLETED_OUTSIDE = "completed_outside", "مكتمل بره المركز"


class Surface(models.TextChoices):
    WHOLE = "whole", "السن كله"
    OCCLUSAL = "occlusal", "من فوق"
    MESIAL = "mesial", "أمامي"
    DISTAL = "distal", "خلفي"
    BUCCAL = "buccal", "خارجي"
    LINGUAL = "lingual", "داخلي"


class PriceSource(models.TextChoices):
    CASH = "cash", "سعر المركز"
    COMPANY = "company", "قائمة أسعار الشركة"


class ToothCondition(models.TextChoices):
    """The state of the tooth itself, apart from any procedure on it."""

    MISSING = "missing", "مفقود"
    CROWN = "crown", "تاج"
    IMPLANT = "implant", "زرعة"


class UndoStatus(models.TextChoices):
    REQUESTED = "requested", "مطلوب"
    APPROVED = "approved", "معتمد"
    REFUSED = "refused", "مرفوض"
    CANCELLED = "cancelled", "ملغي"


class PlanStatus(models.TextChoices):
    PROPOSED = "proposed", "مقترحة"
    ACCEPTED = "accepted", "مقبولة"
    SUPERSEDED = "superseded", "مستبدلة"


class TreatmentPlan(BranchScopedModel):
    """Alternative plans for one patient; the doctor writes them, reception records consent.

    Entries are linked to the plan they belong to, so two plans can be compared and one accepted.
    """

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="treatment_plans"
    )
    title = models.CharField(max_length=120)
    status = models.CharField(
        max_length=10, choices=PlanStatus.choices, default=PlanStatus.PROPOSED
    )
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=300, blank=True, default="")
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        indexes = [models.Index(fields=["patient", "status"], name="plan_patient_status")]
        constraints = [
            # One accepted plan per patient, enforced by the database as well as the service.
            models.UniqueConstraint(
                fields=["patient"],
                condition=models.Q(status="accepted", is_deleted=False),
                name="one_accepted_plan",
            ),
        ]


class ProcedureType(BaseModel):
    """Colour and order are settings, not code (spec 04): editable from the settings screen."""

    code = models.CharField(max_length=30, unique=True)
    name_ar = models.CharField(max_length=80)
    # Hex colour the chart draws this type in. `#RRGGBB`.
    color = models.CharField(max_length=7)
    sort = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # This procedure needs an X-ray first, so the chart row carries "بحاجة لأشعة" beside it
    # (Youssef, 7 Dec). A setting the centre edits per type, and a warning only: it never blocks a
    # booking, a completion or anything else.
    xray_note = models.BooleanField(default=False)
    # Priced through this billing procedure once the completed-procedure money model lands.
    billing_procedure = models.ForeignKey(
        "billing.Procedure", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["sort", "code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(color__regex=r"^#[0-9A-Fa-f]{6}$"), name="type_color_hex"
            ),
        ]

    def __str__(self) -> str:
        return self.name_ar


class ToothEntry(BranchScopedModel):
    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="tooth_entries"
    )
    dentition = models.CharField(max_length=9, choices=Dentition.choices)
    # FDI notation: permanent 11-48, primary 51-85 (spec 04 numbers each quadrant 1-8 / A-E).
    tooth = models.CharField(max_length=2)
    procedure_type = models.ForeignKey(
        ProcedureType, on_delete=models.PROTECT, related_name="entries"
    )
    surface = models.CharField(max_length=8, choices=Surface.choices, default=Surface.WHOLE)
    status = models.CharField(
        max_length=17, choices=ProcedureStatus.choices, default=ProcedureStatus.PLANNED
    )
    # Null while a procedure is planned by someone who is not a doctor; a doctor recording it
    # becomes its doctor. The undo path for Completed arrives with slice 4.
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=300, blank=True, default="")
    # The doctor whose grade the price was read at, set with the freeze (MONEY-RULES 27): the one
    # who completed it, which is not always the one who recorded it. The invoice line carries them.
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    # Frozen at completion (MONEY-RULES 28): what this procedure cost and who carries it. Null
    # until the doctor marks it completed; never recomputed afterwards.
    gross_pt = models.BigIntegerField(null=True, blank=True)
    discount_pt = models.BigIntegerField(default=0)
    # The share of the gross the company carries (MONEY-RULES 27, 29, 33): a percent company's own
    # percent of the center price, or the card's coverage of the listed price. Null for cash.
    coverage_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    # A percent company's own percent, kept apart from the coverage above. Null otherwise.
    company_share_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    company_share_pt = models.BigIntegerField(default=0)
    patient_share_pt = models.BigIntegerField(default=0)
    price_source = models.CharField(
        max_length=8, choices=PriceSource.choices, blank=True, default=""
    )
    priced_at = models.DateTimeField(null=True, blank=True)
    # The price row the freeze read, and the invoice line that billed the patient share. Both are
    # set once: the row keeps the freeze reproducible, the line stops billing a procedure twice.
    price = models.ForeignKey(
        "billing.ProcedurePrice",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    invoice_line = models.ForeignKey(
        "billing.InvoiceLine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="chart_entries",
    )
    # The plan this procedure belongs to.
    plan = models.ForeignKey(
        TreatmentPlan, null=True, blank=True, on_delete=models.PROTECT, related_name="entries"
    )
    # The visit this procedure happened in, when the chart was opened from the calendar. The
    # duplicate guard scopes to it; when it is empty the Cairo day stands in for the visit, so a
    # screen that does not pass an appointment still refuses a double-click (Main, 5 Dec).
    appointment = models.ForeignKey(
        "appointments.Appointment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="chart_entries",
    )
    # The day the procedure was completed, in the centre's timezone: the visit's stand-in when
    # there is no appointment, and the thing the day-scoped guard indexes on.
    completed_on = models.DateField(null=True, blank=True)
    # When the completion was written, stamped once and never rewritten. updated_at is "last
    # touched" - voiding an old invoice moves it to today - so the duplicate guard cannot read it
    # (Main, 5 Dec).
    completed_at = models.DateTimeField(null=True, blank=True)

    @property
    def latest_undo(self):
        """The newest undo request that was not taken back (MONEY-RULES 37): what the chart
        shows on the entry, so the next doctor who opens this tooth sees that a completion was
        undone and why."""
        if not hasattr(self, "_latest_undo"):
            self._latest_undo = (
                self.undo_requests.exclude(status="cancelled")
                .select_related("requested_by", "decided_by", "entry__procedure_type")
                .order_by("-requested_at", "-pk")
                .first()
            )
        return self._latest_undo

    class Meta:
        indexes = [
            models.Index(fields=["patient", "dentition"], name="tooth_patient_set"),
            # The live signal's chart stamp for a branch, read from the index alone.
            models.Index(
                fields=["branch", "updated_at"],
                name="tooth_branch_updated",
            ),
            # The same stamp for one patient, which is what an open chart asks for: a doctor's
            # screen must never jump because another patient in the branch was charted.
            models.Index(
                fields=["patient", "updated_at"],
                name="tooth_patient_updated",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(patient_share_pt__gte=0) & models.Q(company_share_pt__gte=0),
                name="tooth_shares_not_negative",
            ),
            # The same tooth is never completed twice for the same procedure, even if two requests
            # arrive at once: a double submit is a second click, not a second filling, and the
            # database refuses it even if a future code path forgets the patient lock
            # (reviewer, 5 Dec). An undo moves the status away and frees the slot.
            # One completion per visit, not per tooth for ever: a filling done three months ago
            # must not block a real one today (Youssef, 5 Dec). The visit is the appointment when
            # the chart was opened from the calendar, and the Cairo day when it was not.
            models.UniqueConstraint(
                fields=["patient", "appointment", "dentition", "tooth", "procedure_type"],
                condition=models.Q(status="completed", is_deleted=False, appointment__isnull=False),
                name="one_live_completion_per_visit",
            ),
            models.UniqueConstraint(
                fields=["patient", "completed_on", "dentition", "tooth", "procedure_type"],
                condition=models.Q(status="completed", is_deleted=False, appointment__isnull=True),
                name="one_live_completion_per_day",
            ),
        ]


class ToothConditionRow(BranchScopedModel):
    """One state per tooth per patient. No row means the tooth is present and unremarkable."""

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="tooth_conditions"
    )
    dentition = models.CharField(max_length=9, choices=Dentition.choices)
    tooth = models.CharField(max_length=2)
    condition = models.CharField(max_length=8, choices=ToothCondition.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "tooth"],
                condition=models.Q(is_deleted=False),
                name="uniq_live_tooth_condition",
            ),
        ]


class UndoRequest(BranchScopedModel):
    """Asking to take a completed procedure back off the account (MONEY-RULES 37, spec 04).

    approved means applied: the decision and the money move commit together, so there is no
    approved-but-not-applied state to get stuck in. A direct undo (chart.undo_direct) is created
    already approved with direct=True and decided_by set to the actor.

    The freeze the undo removed is kept here, column for column, because the entry goes back to
    planned and carries none of it (MONEY-RULES 28).
    """

    entry = models.ForeignKey(ToothEntry, on_delete=models.PROTECT, related_name="undo_requests")
    status = models.CharField(
        max_length=9, choices=UndoStatus.choices, default=UndoStatus.REQUESTED, db_index=True
    )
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
    # True when chart.undo_direct applied it with no request behind it.
    direct = models.BooleanField(default=False)
    applied_at = models.DateTimeField(null=True, blank=True)
    # The line written beside the charge, at the charge's own frozen price.
    reversal_line = models.ForeignKey(
        "billing.InvoiceLine", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # The freeze as it stood when the undo was applied.
    gross_pt = models.BigIntegerField(null=True, blank=True)
    discount_pt = models.BigIntegerField(default=0)
    patient_share_pt = models.BigIntegerField(default=0)
    company_share_pt = models.BigIntegerField(default=0)
    coverage_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    company_share_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    price_source = models.CharField(max_length=8, blank=True, default="")
    price = models.ForeignKey(
        "billing.ProcedurePrice", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    invoice_line = models.ForeignKey(
        "billing.InvoiceLine", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-requested_at", "-pk"]
        indexes = [models.Index(fields=["entry", "status"], name="undo_entry_status")]
        constraints = [
            # One open request per procedure: a second one would ask the same question twice.
            models.UniqueConstraint(
                fields=["entry"],
                condition=models.Q(status="requested", is_deleted=False),
                name="uniq_open_undo",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_id}: {self.status}"
