"""Patient identity and medical history (ARCHITECTURE.md s2). One file per patient per branch."""

from __future__ import annotations

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models import Q

from apps.core.models import Branch, BranchScopedModel


class Gender(models.TextChoices):
    MALE = "male"
    FEMALE = "female"


class PayerType(models.TextChoices):
    CASH = "cash"
    CORPORATE = "corporate"


class PatientFileCounter(models.Model):
    """The last file number handed out in a branch. Locked per branch while a number is taken, so
    two receptionists can never get the same one. A create that rolls back rolls its number back
    too, so the next patient gets it: numbers are never shared, never skipped for a live file."""

    branch = models.OneToOneField(Branch, on_delete=models.PROTECT, related_name="+")
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.branch_id}:{self.last_number}"


class Patient(BranchScopedModel):
    file_number = models.CharField(max_length=12, editable=False)  # MI-000123, immutable
    full_name = models.CharField(max_length=120)
    name_search = models.CharField(max_length=120, editable=False)  # normalised, for search
    phone_raw = models.CharField(max_length=40)  # as typed
    phone = models.CharField(max_length=16)  # canonical +20XXXXXXXXXX
    phone2_raw = models.CharField(max_length=40, blank=True, default="")
    phone2 = models.CharField(max_length=16, blank=True, default="")
    # NULL, not "": many patients have no ID, and the unique index must ignore them.
    national_id = models.CharField(max_length=14, null=True, blank=True)  # noqa: DJ001
    birth_date = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices)
    address = models.CharField(max_length=300, blank=True, default="")
    source = models.CharField(max_length=120, blank=True, default="")  # referral / how they came
    family_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # reference only (spec 04): each patient keeps a separate account

    # Medical history (spec 07: the medical file is approved in full)
    allergies = models.TextField(blank=True, default="")
    chronic_conditions = models.TextField(blank=True, default="")
    current_medication = models.TextField(blank=True, default="")
    is_pregnant = models.BooleanField(null=True, blank=True)  # null: not asked / not applicable
    is_smoker = models.BooleanField(null=True, blank=True)
    medical_notes = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")

    # Who pays (MONEY-RULES 23-26). Cash patients have no company and no card number; corporate
    # ones need both. The invoice copies these at draft time and then never reads them again.
    payer_type = models.CharField(max_length=9, choices=PayerType.choices, default=PayerType.CASH)
    company = models.ForeignKey(
        "insurance.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    medical_card_number = models.CharField(max_length=30, blank=True, default="")
    # The share of the company's listed price the card covers (MONEY-RULES 33): 10000 means the
    # company carries the whole price and the patient nothing, which is the usual case (Youssef,
    # voice 59382664). Only a corporate patient has a card; a cash patient keeps the whole 100%.
    coverage_percent_bp = models.PositiveIntegerField(default=10_000)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(payer_type="cash", company__isnull=True, medical_card_number="")
                | Q(payer_type="corporate", company__isnull=False) & ~Q(medical_card_number=""),
                name="patient_payer_is_consistent",
            ),
            # Coverage is a percent (0-100) and a cash patient is not covered by anyone.
            models.CheckConstraint(
                condition=Q(coverage_percent_bp__lte=10_000)
                & (Q(payer_type="corporate") | Q(coverage_percent_bp=10_000)),
                name="patient_coverage_consistent",
            ),
            # One card number per company among live patients.
            models.UniqueConstraint(
                fields=["company", "medical_card_number"],
                condition=Q(is_deleted=False, company__isnull=False),
                name="uniq_live_company_card",
            ),
            models.UniqueConstraint(fields=["file_number"], name="uniq_patient_file_number"),
            # One live file per national ID in the center (one center per deployment).
            models.UniqueConstraint(
                fields=["national_id"],
                condition=Q(is_deleted=False, national_id__isnull=False),
                name="uniq_live_patient_national_id",
            ),
        ]
        indexes = [
            # Trigram indexes serve the receptionist's partial name and phone search.
            GinIndex(OpClass("name_search", name="gin_trgm_ops"), name="patient_name_trgm"),
            GinIndex(OpClass("phone", name="gin_trgm_ops"), name="patient_phone_trgm"),
            GinIndex(OpClass("phone2", name="gin_trgm_ops"), name="patient_phone2_trgm"),
            models.Index(fields=["national_id"], name="patient_national_id_idx"),
            models.Index(fields=["file_number"], name="patient_file_number_idx"),
        ]

    def __str__(self) -> str:
        return self.file_number
