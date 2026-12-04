"""The medical file's clinical documents: x-rays, prescriptions and signed consents (spec 04).

Every write is audited in the same transaction. A file's type is decided by its magic bytes,
never by its extension or Content-Type, and the bytes land under a randomised name outside the
web root; they are read only through the authenticated endpoint that checks the patient-file
permission and branch scope (SECURITY.md s6).
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Max, Sum

from apps.core.errors import ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.services.audit import record_audit
from apps.patients.models import (
    Consent,
    Patient,
    PatientDocument,
    Prescription,
    PrescriptionDrug,
)

# SECURITY.md s6: 15 MB per file, and a total per patient enforced here rather than in the form.
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_PATIENT_BYTES = 200 * 1024 * 1024
IMAGE_TYPES = ("jpg", "png")
# Whitelist by magic bytes: a .png that is really a zip, or a PDF renamed .jpg, is refused.
MAGIC: tuple[tuple[bytes, str, str], ...] = (
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"%PDF-", "pdf", "application/pdf"),
)


def sniff(head: bytes) -> tuple[str, str] | None:
    """The (extension, mime) the file's first bytes prove it is, or None for anything else."""
    for magic, ext, mime in MAGIC:
        if head.startswith(magic):
            return ext, mime
    return None


def validated_upload(upload, *, images_only: bool = False) -> tuple[str, str, int]:
    """Check size and type before anything touches storage, and hand back what the file is."""
    size = getattr(upload, "size", 0) or 0
    if size == 0:
        raise ValidationFailed(
            "The file is empty.",
            field_errors={"file": ["The file is empty."]},
            code="empty_file",
        )
    if size > MAX_FILE_BYTES:
        raise ValidationFailed(
            "The file is larger than 15 MB.",
            field_errors={"file": ["Larger than 15 MB."]},
            code="file_too_large",
        )
    head = upload.read(132)
    upload.seek(0)
    if len(head) >= 132 and head[128:132] == b"DICM":
        raise ValidationFailed(
            "DICOM files are not supported yet: upload a JPG, PNG or PDF.",
            field_errors={"file": ["DICOM is not supported."]},
            code="unsupported_dicom",
        )
    head = upload.read(8)
    upload.seek(0)
    found = sniff(head)
    if found is None or (images_only and found[0] not in IMAGE_TYPES):
        raise ValidationFailed(
            "Unsupported file type: upload a JPG, PNG or PDF.",
            field_errors={"file": ["JPG, PNG or PDF."]},
            code="unsupported_file_type",
        )
    ext, mime = found
    return ext, mime, size


def _patient_bytes(patient: Patient) -> int:
    total = PatientDocument.objects.filter(patient=patient).aggregate(t=Sum("size_bytes"))["t"]
    return total or 0


def _document_snapshot(doc: PatientDocument) -> dict:
    return {
        "id": doc.pk,
        "patient": doc.patient_id,
        "name": doc.original_name,
        "mime": doc.mime_type,
        "size": doc.size_bytes,
        "taken_on": doc.taken_on.isoformat() if doc.taken_on else None,
    }


@transaction.atomic
def add_document(
    *,
    user: User,
    patient: Patient,
    upload,
    taken_on: date | None = None,
    note: str = "",
    ip: str | None = None,
) -> PatientDocument:
    ext, mime, size = validated_upload(upload)
    if _patient_bytes(patient) + size > MAX_PATIENT_BYTES:
        raise ValidationFailed(
            "This patient's file is at its size limit.",
            field_errors={"file": ["The patient's file is full."]},
            code="patient_storage_full",
        )
    doc = PatientDocument.objects.create(
        branch=patient.branch,
        patient=patient,
        file=upload,
        ext=ext,
        mime_type=mime,
        original_name=(getattr(upload, "name", "") or "file")[:160],
        size_bytes=size,
        taken_on=taken_on,
        note=note[:300],
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=patient.branch,
        object_type="patient_document",
        object_id=doc.pk,
        after=_document_snapshot(doc),
        ip=ip,
    )
    return doc


@transaction.atomic
def delete_document(
    *, user: User, document: PatientDocument, reason: str, ip: str | None = None
) -> PatientDocument:
    if not reason.strip():
        raise ValidationFailed(
            "Say why the file is being removed.",
            field_errors={"reason": ["Required."]},
            code="delete_reason_required",
        )
    before = _document_snapshot(document)
    document.delete_reason = reason.strip()[:300]
    document.is_deleted = True
    document.deleted_by = user
    document.save(update_fields=["delete_reason", "is_deleted", "deleted_by", "updated_at"])
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=document.branch,
        object_type="patient_document",
        object_id=document.pk,
        before=before,
        reason=document.delete_reason,
        ip=ip,
    )
    return document


def _prescription_snapshot(prescription: Prescription) -> dict:
    return {
        "id": prescription.pk,
        "patient": prescription.patient_id,
        "issued_on": prescription.issued_on.isoformat(),
        "drugs": [
            {"name": d.name, "dose": d.dose, "frequency": d.frequency, "duration": d.duration}
            for d in prescription.drugs.all()
        ],
    }


@transaction.atomic
def add_prescription(
    *,
    user: User,
    patient: Patient,
    issued_on: date,
    drugs: list[dict],
    notes: str = "",
    ip: str | None = None,
) -> Prescription:
    named = [d for d in drugs if (d.get("name") or "").strip()]
    if not named:
        raise ValidationFailed(
            "A prescription needs at least one drug.",
            field_errors={"drugs": ["Add one drug."]},
            code="drug_required",
        )
    prescription = Prescription.objects.create(
        branch=patient.branch,
        patient=patient,
        doctor=user,
        issued_on=issued_on,
        notes=notes,
        created_by=user,
        updated_by=user,
    )
    for position, drug in enumerate(named):
        PrescriptionDrug.objects.create(
            prescription=prescription,
            position=position,
            name=drug["name"].strip()[:120],
            dose=(drug.get("dose") or "").strip()[:80],
            frequency=(drug.get("frequency") or "").strip()[:80],
            duration=(drug.get("duration") or "").strip()[:80],
            instructions=(drug.get("instructions") or "").strip()[:200],
            created_by=user,
            updated_by=user,
        )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=patient.branch,
        object_type="prescription",
        object_id=prescription.pk,
        after=_prescription_snapshot(prescription),
        ip=ip,
    )
    return prescription


@transaction.atomic
def add_consent(
    *,
    user: User,
    patient: Patient,
    procedure: str,
    text_agreed: str,
    signed_on: date,
    signature,
    ip: str | None = None,
) -> Consent:
    if not procedure.strip():
        raise ValidationFailed(
            "Name the procedure the consent is for.",
            field_errors={"procedure": ["Required."]},
            code="procedure_required",
        )
    if not text_agreed.strip():
        raise ValidationFailed(
            "The consent text is missing.",
            field_errors={"text_agreed": ["Required."]},
            code="consent_text_required",
        )
    ext, mime, size = validated_upload(signature, images_only=True)
    last = (
        Consent.objects.filter(patient=patient, procedure=procedure.strip()[:160]).aggregate(
            v=Max("version")
        )["v"]
        or 0
    )
    previous = (
        Consent.objects.filter(patient=patient, procedure=procedure.strip()[:160])
        .order_by("-version")
        .first()
    )
    consent = Consent.objects.create(
        branch=patient.branch,
        patient=patient,
        procedure=procedure.strip()[:160],
        text_agreed=text_agreed.strip(),
        signed_on=signed_on,
        taken_by=user,
        signature=signature,
        signature_ext=ext,
        signature_mime=mime,
        signature_size=size,
        version=last + 1,
        supersedes=previous,
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=patient.branch,
        object_type="consent",
        object_id=consent.pk,
        after={
            "id": consent.pk,
            "patient": patient.pk,
            "procedure": consent.procedure,
            "version": consent.version,
            "signed_on": consent.signed_on.isoformat(),
        },
        ip=ip,
    )
    return consent
