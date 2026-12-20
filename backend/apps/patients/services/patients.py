"""Patient quick-create service with concurrency-safe file numbering and phone duplicate check."""

from __future__ import annotations

from django.db import transaction

from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, Branch, User
from apps.core.permissions import require_branch_access
from apps.core.services.audit import record_audit
from apps.patients.models import Patient
from apps.patients.normalize import normalize_name, normalize_phone


def _next_file_number(branch: Branch) -> str:
    prefix = f"{branch.code}-"
    existing_nums = Patient.all_objects.filter(
        branch=branch, file_number__startswith=prefix
    ).values_list("file_number", flat=True)
    max_seq = 0
    for code in existing_nums:
        suffix = code[len(prefix) :]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    return f"{prefix}{max_seq + 1:05d}"


@transaction.atomic
def create_patient(
    *,
    user: User,
    branch_id: int,
    full_name: str,
    phone: str,
    allow_duplicate_phone: bool = False,
    notes: str = "",
    source: str = "",
    trace_id: str = "",
) -> Patient:
    branch = require_branch_access(user, branch_id)
    cleaned_name = (full_name or "").strip()
    if len(cleaned_name) < 2:
        raise ValidationFailed(
            "اسم المريض قصير جداً",
            code="invalid_name",
            field_errors={"full_name": ["أدخل اسم المريض (حرفين على الأقل)"]},
        )
    norm_phone = normalize_phone(phone)
    norm_name = normalize_name(cleaned_name)

    locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
    if not allow_duplicate_phone:
        existing = Patient.objects.filter(branch=locked_branch, phone=norm_phone).first()
        if existing is not None:
            raise InvariantViolation(
                "رقم الهاتف مسجل لمريض آخر في هذا الفرع",
                code="duplicate_phone",
                field_errors={
                    "phone": ["رقم الهاتف مسجل بالفعل"],
                    "existing_patient_id": [str(existing.pk)],
                    "existing_patient_name": [existing.full_name],
                },
            )

    file_number = _next_file_number(locked_branch)
    patient = Patient.objects.create(
        branch=locked_branch,
        file_number=file_number,
        full_name=cleaned_name,
        normalized_name=norm_name,
        phone=norm_phone,
        notes=(notes or "").strip(),
        source=(source or "").strip(),
        created_by=user,
        updated_by=user,
    )
    record_audit(
        actor=user,
        branch=locked_branch,
        action=AuditAction.CREATE,
        resource_type="patient",
        resource_id=patient.pk,
        summary=f"إضافة مريض {patient.file_number}",
        changes={
            "file_number": patient.file_number,
            "allow_duplicate_phone": allow_duplicate_phone,
        },
        trace_id=trace_id,
    )
    return patient
