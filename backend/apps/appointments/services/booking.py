"""Appointment booking, rescheduling, status transitions, and soft deletion."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    HOLDING_STATUSES,
    Appointment,
    AppointmentStatus,
    BranchHours,
    Clinic,
    DoctorSchedule,
)
from apps.appointments.selectors import get_appointment_in_branch
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, Branch, RoleCode, User
from apps.core.permissions import require_branch_access
from apps.core.services.audit import record_audit
from apps.patients.selectors import get_patient_for_booking

CAIRO_TZ = ZoneInfo("Africa/Cairo")


def _to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _validate_slot(
    *,
    branch: Branch,
    doctor: User,
    starts_at: datetime,
    duration_minutes: int,
) -> tuple[datetime, datetime]:
    if duration_minutes not in ALLOWED_DURATIONS:
        raise ValidationFailed(
            "مدة الموعد غير مسموحة",
            code="invalid_duration",
            field_errors={"duration_minutes": ["المدد المتاحة: 15، 30، 45، 60، 90، 120 دقيقة"]},
        )

    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=CAIRO_TZ)
    local_start = starts_at.astimezone(CAIRO_TZ).replace(second=0, microsecond=0)
    if local_start.minute % 15 != 0:
        raise ValidationFailed(
            "وقت البدء يجب أن يكون على شبكة 15 دقيقة",
            code="invalid_slot_alignment",
            field_errors={"starts_at": ["اختر وقتاً بمضاعفات 15 دقيقة"]},
        )

    start_utc = local_start.astimezone(UTC)
    end_utc = start_utc + timedelta(minutes=duration_minutes)
    local_end = end_utc.astimezone(CAIRO_TZ)

    start_min = local_start.hour * 60 + local_start.minute
    end_min = start_min + duration_minutes
    if local_end.date() != local_start.date() and not (
        local_end.date() == local_start.date() + timedelta(days=1)
        and local_end.hour == 0
        and local_end.minute == 0
    ):
        raise ValidationFailed(
            "الموعد يجب أن ينتهي في نفس اليوم",
            code="spans_midnight",
            field_errors={"duration_minutes": ["الموعد يتجاوز منتصف الليل"]},
        )

    # Check branch hours (missing row => open 24h; close_time 00:00 => 1440).
    hours = BranchHours.objects.filter(branch=branch, weekday=local_start.weekday()).first()
    if hours is not None:
        if hours.is_closed or hours.open_time is None or hours.close_time is None:
            raise ValidationFailed(
                "الفرع مغلق في هذا اليوم",
                code="branch_closed",
                field_errors={"starts_at": ["الفرع مغلق في هذا اليوم"]},
            )
        open_min = _to_minutes(hours.open_time)
        close_min = 1440 if hours.close_time == time(0, 0) else _to_minutes(hours.close_time)
        if start_min < open_min or end_min > close_min:
            raise ValidationFailed(
                "الوقت خارج ساعات عمل الفرع",
                code="outside_branch_hours",
                field_errors={"starts_at": ["اختر وقتاً داخل ساعات عمل الفرع"]},
            )

    # Check doctor schedule if configured for this weekday.
    sched = DoctorSchedule.objects.filter(
        branch=branch, doctor=doctor, weekday=local_start.weekday()
    ).first()
    if sched is not None:
        doc_start = _to_minutes(sched.start_time)
        doc_end = 1440 if sched.end_time == time(0, 0) else _to_minutes(sched.end_time)
        if start_min < doc_start or end_min > doc_end:
            raise ValidationFailed(
                "الوقت خارج مواعيد الطبيب لهذا اليوم",
                code="outside_doctor_hours",
                field_errors={"starts_at": ["اختر وقتاً داخل ساعات عمل الطبيب"]},
            )
        if sched.break_start is not None and sched.break_end is not None:
            brk_start = _to_minutes(sched.break_start)
            brk_end = _to_minutes(sched.break_end)
            if start_min < brk_end and end_min > brk_start:
                raise ValidationFailed(
                    "الوقت يتعارض مع استراحة الطبيب",
                    code="during_doctor_break",
                    field_errors={"starts_at": ["هذا الوقت يقع ضمن استراحة الطبيب"]},
                )

    return start_utc, end_utc


def _resolve_doctor(branch: Branch, doctor_id: int) -> User:
    doctor = User.objects.filter(
        pk=doctor_id, is_active=True, role=RoleCode.DOCTOR, branches=branch
    ).first()
    if doctor is None:
        raise NotFoundInBranch("الطبيب غير موجود في هذا الفرع", code="doctor_not_found")
    return doctor


def _resolve_clinic(branch: Branch, clinic_id: int | None) -> Clinic | None:
    if clinic_id is None:
        return None
    clinic = Clinic.objects.filter(pk=clinic_id, branch=branch, is_active=True).first()
    if clinic is None:
        raise NotFoundInBranch("العيادة غير موجودة في هذا الفرع", code="clinic_not_found")
    return clinic


@transaction.atomic
def book_appointment(
    *,
    user: User,
    branch_id: int,
    patient_id: int,
    doctor_id: int,
    starts_at: datetime,
    duration_minutes: int,
    clinic_id: int | None = None,
    notes: str = "",
    trace_id: str = "",
) -> Appointment:
    branch = require_branch_access(user, branch_id)
    patient = get_patient_for_booking(user=user, patient_id=patient_id, branch_id=branch.pk)
    doctor = _resolve_doctor(branch, doctor_id)
    clinic = _resolve_clinic(branch, clinic_id)
    if clinic is None:
        local_day = (
            starts_at.astimezone(CAIRO_TZ).weekday() if starts_at.tzinfo else starts_at.weekday()
        )
        sched = DoctorSchedule.objects.filter(
            branch=branch, doctor=doctor, weekday=local_day
        ).first()
        if sched and sched.clinic_id:
            clinic = sched.clinic

    start_utc, end_utc = _validate_slot(
        branch=branch, doctor=doctor, starts_at=starts_at, duration_minutes=duration_minutes
    )
    try:
        with transaction.atomic():
            appt = Appointment.objects.create(
                branch=branch,
                patient=patient,
                doctor=doctor,
                clinic=clinic,
                starts_at=start_utc,
                ends_at=end_utc,
                duration_minutes=duration_minutes,
                status=AppointmentStatus.BOOKED,
                notes=(notes or "").strip(),
                created_by=user,
                updated_by=user,
            )
    except IntegrityError as exc:
        raise InvariantViolation(
            "يوجد تعارض مع حجز آخر في نفس الوقت",
            code="slot_conflict",
            field_errors={"starts_at": ["هذه الفترة محجوزة بالفعل للطبيب أو العيادة"]},
        ) from exc

    record_audit(
        actor=user,
        branch=branch,
        action=AuditAction.CREATE,
        resource_type="appointment",
        resource_id=appt.pk,
        summary=f"حجز موعد للمريض {patient.full_name}",
        changes={
            "patient_id": patient.pk,
            "doctor_id": doctor.pk,
            "clinic_id": clinic.pk if clinic else None,
            "starts_at": start_utc.isoformat(),
            "duration_minutes": duration_minutes,
        },
        trace_id=trace_id,
    )
    return appt


@transaction.atomic
def reschedule_appointment(
    *,
    user: User,
    appointment_id: int,
    starts_at: datetime | None = None,
    duration_minutes: int | None = None,
    doctor_id: int | None = None,
    clinic_id: int | None = None,
    clinic_provided: bool = False,
    notes: str | None = None,
    trace_id: str = "",
) -> Appointment:
    appt = get_appointment_in_branch(user=user, appointment_id=appointment_id)
    new_doctor = _resolve_doctor(appt.branch, doctor_id) if doctor_id is not None else appt.doctor
    new_clinic = _resolve_clinic(appt.branch, clinic_id) if clinic_provided else appt.clinic
    new_start = starts_at if starts_at is not None else appt.starts_at
    new_dur = duration_minutes if duration_minutes is not None else appt.duration_minutes

    start_utc, end_utc = _validate_slot(
        branch=appt.branch, doctor=new_doctor, starts_at=new_start, duration_minutes=new_dur
    )
    old_snapshot = {
        "doctor_id": appt.doctor_id,
        "clinic_id": appt.clinic_id,
        "starts_at": appt.starts_at.isoformat(),
        "duration_minutes": appt.duration_minutes,
    }
    appt.doctor = new_doctor
    appt.clinic = new_clinic
    appt.starts_at = start_utc
    appt.ends_at = end_utc
    appt.duration_minutes = new_dur
    if notes is not None:
        appt.notes = notes.strip()
    appt.updated_by = user

    try:
        with transaction.atomic():
            appt.save()
    except IntegrityError as exc:
        raise InvariantViolation(
            "يوجد تعارض مع حجز آخر في الوقت الجديد",
            code="slot_conflict",
            field_errors={"starts_at": ["هذه الفترة محجوزة بالفعل للطبيب أو العيادة"]},
        ) from exc

    record_audit(
        actor=user,
        branch=appt.branch,
        action=AuditAction.UPDATE,
        resource_type="appointment",
        resource_id=appt.pk,
        summary="تعديل/نقل موعد",
        changes={
            "before": old_snapshot,
            "after": {
                "doctor_id": new_doctor.pk,
                "clinic_id": new_clinic.pk if new_clinic else None,
                "starts_at": start_utc.isoformat(),
                "duration_minutes": new_dur,
            },
        },
        trace_id=trace_id,
    )
    return appt


@transaction.atomic
def change_appointment_status(
    *,
    user: User,
    appointment_id: int,
    new_status: str,
    postponed_to: datetime | None = None,
    notes: str | None = None,
    trace_id: str = "",
) -> Appointment:
    appt = get_appointment_in_branch(user=user, appointment_id=appointment_id)
    if new_status not in AppointmentStatus.values:
        raise ValidationFailed(
            "حالة الموعد غير صالحة",
            code="invalid_status",
            field_errors={"status": ["اختر حالة من القائمة المعتمدة"]},
        )
    old_status = appt.status
    if old_status == new_status and notes is None and postponed_to is None:
        return appt

    appt.status = new_status
    if new_status == AppointmentStatus.POSTPONED:
        appt.postponed_to = postponed_to
    elif new_status in HOLDING_STATUSES:
        appt.postponed_to = None
    if notes is not None:
        appt.notes = notes.strip()
    appt.updated_by = user

    try:
        with transaction.atomic():
            appt.save()
    except IntegrityError as exc:
        raise InvariantViolation(
            "لا يمكن إعادة تفعيل هذا الموعد لوجود حجز آخر في نفس الوقت",
            code="slot_conflict",
        ) from exc

    record_audit(
        actor=user,
        branch=appt.branch,
        action=AuditAction.STATUS_CHANGE,
        resource_type="appointment",
        resource_id=appt.pk,
        summary=f"تغيير حالة الموعد إلى {new_status}",
        changes={"from": old_status, "to": new_status},
        trace_id=trace_id,
    )
    return appt


@transaction.atomic
def soft_delete_appointment(*, user: User, appointment_id: int, trace_id: str = "") -> None:
    appt = get_appointment_in_branch(user=user, appointment_id=appointment_id)
    appt.soft_delete(by=user)
    record_audit(
        actor=user,
        branch=appt.branch,
        action=AuditAction.DELETE,
        resource_type="appointment",
        resource_id=appt.pk,
        summary="حذف موعد",
        trace_id=trace_id,
    )
