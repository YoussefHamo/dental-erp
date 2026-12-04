"""The dental chart (spec 04, "شارت الأسنان").

A tooth entry is one procedure recorded on one tooth surface. The colour drawn on the chart is
always the colour of the procedure type, never of the status: planned draws a dashed outline,
completed draws a solid fill (spec 04). Money, the treatment plan and the visit are not on this
model yet; they arrive with the slices that own them.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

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
    # percent of the center price, or the patient card's coverage of the company's listed price.
    # Null for a cash patient, who is covered by nobody.
    coverage_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    # A percent company's own percent, kept apart from the coverage used above so the two percents
    # never get confused. Null for a price-list company and for a cash patient.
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
    # The plan this procedure belongs to. The visit link comes with the slice that uses it.
    plan = models.ForeignKey(
        TreatmentPlan, null=True, blank=True, on_delete=models.PROTECT, related_name="entries"
    )

    class Meta:
        indexes = [models.Index(fields=["patient", "dentition"], name="tooth_patient_set")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(patient_share_pt__gte=0) & models.Q(company_share_pt__gte=0),
                name="tooth_shares_not_negative",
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
