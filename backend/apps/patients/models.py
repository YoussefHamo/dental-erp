"""Patient identity and medical history (ARCHITECTURE.md s2). One file per patient per branch."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel, Branch, BranchScopedModel


def consent_upload_to(instance, filename: str) -> str:
    """The signed image of a consent, stored beside the file's documents, randomised."""
    name = uuid.uuid4().hex
    base = f"patients/{instance.branch_id}/{instance.patient_id}/consents"
    return f"{base}/{name}.{instance.signature_ext}"


def document_upload_to(instance, filename: str) -> str:
    """Randomised path outside the web root (SECURITY.md s6). The name is display metadata only."""
    return f"patients/{instance.branch_id}/{instance.patient_id}/{uuid.uuid4().hex}.{instance.ext}"


def preview_upload_to(instance, filename: str) -> str:
    """The rendered PNG of a DICOM: same rules as the original, never a guessable name."""
    return f"patients/{instance.branch_id}/{instance.patient_id}/{uuid.uuid4().hex}.preview.png"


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
    # The card's expiry, used for one thing: a warning when the desk books (Youssef, 7 Dec). It
    # never blocks a booking and never changes a price.
    card_expiry = models.DateField(null=True, blank=True)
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
            # A whole phone number is a prefix of the canonical +20 value. These answer it from an
            # index on any PostgreSQL, with or without pg_trgm (the trigram index above is the one
            # that serves partial numbers and names where the extension is installed).
            models.Index(
                fields=["phone"], name="patient_phone_pat", opclasses=["varchar_pattern_ops"]
            ),
            models.Index(
                fields=["phone2"], name="patient_phone2_pat", opclasses=["varchar_pattern_ops"]
            ),
        ]

    def __str__(self) -> str:
        return self.file_number


class DocumentKind(models.TextChoices):
    """What a file on the medical file is (spec 04, point 9).

    The letter is uploaded as a document and carries no approval number and no letter number, so the
    kind is the only thing that tells a transfer letter apart from an x-ray. `other` is the default
    because a row that was uploaded before this field existed never said what it was."""

    IMAGING = "imaging", "أشعة"
    APPROVAL_LETTER = "approval_letter", "خطاب موافقة"
    TRANSFER_LETTER = "transfer_letter", "خطاب تحويل"
    OTHER = "other", "مستند تاني"


class PatientDocument(BranchScopedModel):
    """An image or PDF on the patient's medical file (spec 04: الأشعة). The bytes never live under
    a static path: they are read only through the authenticated endpoint that checks the file's
    own permissions and branch scope (SECURITY.md s6)."""

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="documents")
    file = models.FileField(upload_to=document_upload_to, max_length=255)
    ext = models.CharField(max_length=5)  # the whitelisted extension, from the sniffed type
    mime_type = models.CharField(max_length=40)
    # A DICOM keeps its original bytes in `file` and a rendered PNG here. The only tags that ever
    # reach `dicom_meta` are the whitelisted ones in services/dicom.py: never the patient name.
    preview_file = models.FileField(upload_to=preview_upload_to, max_length=255, blank=True)
    dicom_meta = models.JSONField(default=dict, blank=True)
    preview_bytes = models.PositiveIntegerField(default=0)  # counts toward the patient's total
    original_name = models.CharField(max_length=160)
    size_bytes = models.PositiveIntegerField()
    kind = models.CharField(
        max_length=16, choices=DocumentKind.choices, default=DocumentKind.OTHER, db_index=True
    )
    taken_on = models.DateField(null=True, blank=True)  # when the image was taken, if known
    note = models.CharField(max_length=300, blank=True, default="")
    # A delete keeps the row and the reason, so the file's history stays readable.
    delete_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["patient", "taken_on"], name="pt_document_patient_idx")]

    @property
    def is_dicom(self) -> bool:
        return self.ext == "dcm"

    def __str__(self) -> str:
        return f"{self.patient_id}:{self.original_name}"


class Prescription(BranchScopedModel):
    """One prescription for one patient (spec 04: الروشتات). No drug database and no interaction
    checking in this slice: the drugs are the free text the doctor wrote."""

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="prescriptions")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    issued_on = models.DateField()
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-issued_on", "-id"]
        indexes = [models.Index(fields=["patient", "issued_on"], name="presc_patient_idx")]

    def __str__(self) -> str:
        return f"{self.patient_id}:{self.issued_on}"


class PrescriptionDrug(BaseModel):
    """One line of a prescription, in the order the doctor wrote it."""

    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name="drugs")
    position = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=120)
    dose = models.CharField(max_length=80, blank=True, default="")
    frequency = models.CharField(max_length=80, blank=True, default="")
    duration = models.CharField(max_length=80, blank=True, default="")
    instructions = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.name


class Consent(BranchScopedModel):
    """A signed consent for one procedure (spec 04: إقرار موافقة موقّع بيتصور ويتخزن لكل إجراء).

    Immutable once written: there is no update path. A replacement is a new row with the next
    version and `supersedes` pointing at the one it replaces, so the old signature is never
    lost (SECURITY.md s6)."""

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="consents")
    procedure = models.CharField(max_length=160)
    text_agreed = models.TextField()
    signed_on = models.DateField()
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    signature = models.FileField(upload_to=consent_upload_to, max_length=255)
    signature_ext = models.CharField(max_length=5)
    signature_mime = models.CharField(max_length=40)
    signature_size = models.PositiveIntegerField()
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-signed_on", "-id"]
        indexes = [models.Index(fields=["patient", "signed_on"], name="consent_patient_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "procedure", "version"], name="uniq_consent_version"
            )
        ]

    def __str__(self) -> str:
        return f"{self.patient_id}:{self.procedure} v{self.version}"
