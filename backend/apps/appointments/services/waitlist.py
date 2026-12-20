"""Daily FIFO waitlist services."""

from __future__ import annotations

from datetime import date, datetime

from django.db import transaction

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    Appointment,
    WaitlistEntry,
    WaitlistStatus,
)
from apps.appointments.selectors import get_waitlist_entry_in_branch
from apps.appointments.services.booking import book_appointment
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, RoleCode, User
from apps.core.permissions import require_branch_access
from apps.core.services.audit import record_audit
from apps.patients.selectors import get_patient_for_booking


@transaction.atomic
def add_to_waitlist(
    *,
    user: User,
    branch_id: int,
    patient_id: int,
    wait_date: date,
    duration_minutes: int = 30,
    doctor_id: int | None = None,
    notes: str = "",
    trace_id: str = "",
) -> WaitlistEntry:
    branch = require_branch_access(user, branch_id)
    patient = get_patient_for_booking(user=user, patient_id=patient_id, branch_id=branch.pk)
    if duration_minutes not in ALLOWED_DURATIONS:
        raise ValidationFailed(
            "مدة الموعد غير مسموحة",
            code="invalid_duration",
            field_errors={"duration_minutes": ["المدد المتاحة: 15، 30، 45، 60، 90، 120 دقيقة"]},
        )

    doctor: User | None = None
    if doctor_id is not None:
        doctor = User.objects.filter(
            pk=doctor_id, is_active=True, role=RoleCode.DOCTOR, branches=branch
        ).first()
        if doctor is None:
            raise NotFoundInBranch("الطبيب غير موجود في هذا الفرع", code="doctor_not_found")

    entry = WaitlistEntry.objects.create(
        branch=branch,
        patient=patient,
        doctor=doctor,
        wait_date=wait_date,
        duration_minutes=duration_minutes,
        notes=(notes or "").strip(),
        status=WaitlistStatus.WAITING,
        created_by=user,
        updated_by=user,
    )
    record_audit(
        actor=user,
        branch=branch,
        action=AuditAction.CREATE,
        resource_type="waitlist_entry",
        resource_id=entry.pk,
        summary=f"إضافة لقائمة الانتظار: {patient.full_name}",
        changes={"wait_date": wait_date.isoformat(), "duration_minutes": duration_minutes},
        trace_id=trace_id,
    )
    return entry


@transaction.atomic
def remove_from_waitlist(*, user: User, entry_id: int, trace_id: str = "") -> WaitlistEntry:
    entry = get_waitlist_entry_in_branch(user=user, entry_id=entry_id)
    if entry.status != WaitlistStatus.WAITING:
        raise InvariantViolation("العنصر لم يعد في قائمة الانتظار", code="waitlist_not_waiting")
    entry.status = WaitlistStatus.REMOVED
    entry.updated_by = user
    entry.save(update_fields=["status", "updated_by", "updated_at"])
    record_audit(
        actor=user,
        branch=entry.branch,
        action=AuditAction.DELETE,
        resource_type="waitlist_entry",
        resource_id=entry.pk,
        summary="إزالة من قائمة الانتظار",
        trace_id=trace_id,
    )
    return entry


@transaction.atomic
def promote_waitlist_entry(
    *,
    user: User,
    entry_id: int,
    doctor_id: int,
    starts_at: datetime,
    duration_minutes: int | None = None,
    clinic_id: int | None = None,
    trace_id: str = "",
) -> Appointment:
    entry = get_waitlist_entry_in_branch(user=user, entry_id=entry_id)
    if entry.status != WaitlistStatus.WAITING:
        raise InvariantViolation("تم التعامل مع هذا الطلب مسبقاً", code="waitlist_not_waiting")
    appt = book_appointment(
        user=user,
        branch_id=entry.branch_id,
        patient_id=entry.patient_id,
        doctor_id=doctor_id,
        starts_at=starts_at,
        duration_minutes=duration_minutes or entry.duration_minutes,
        clinic_id=clinic_id,
        notes=entry.notes,
        trace_id=trace_id,
    )
    entry.status = WaitlistStatus.PROMOTED
    entry.promoted_appointment = appt
    entry.updated_by = user
    entry.save(update_fields=["status", "promoted_appointment", "updated_by", "updated_at"])
    record_audit(
        actor=user,
        branch=entry.branch,
        action=AuditAction.STATUS_CHANGE,
        resource_type="waitlist_entry",
        resource_id=entry.pk,
        summary="ترقية عنصر انتظار لموعد",
        changes={"appointment_id": appt.pk},
        trace_id=trace_id,
    )
    return appt
