"""Schedule settings services: branch working hours, clinics, and doctor schedules."""

from __future__ import annotations

from datetime import time

from django.db import transaction

from apps.appointments.models import BranchHours, Clinic, DoctorSchedule
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, RoleCode, User
from apps.core.permissions import require_branch_access
from apps.core.services.audit import record_audit


def _validate_weekday(weekday: int) -> None:
    if weekday < 0 or weekday > 6:
        raise ValidationFailed(
            "يوم الأسبوع غير صحيح",
            code="invalid_weekday",
            field_errors={"weekday": ["يجب أن يكون بين 0 و6"]},
        )


@transaction.atomic
def upsert_branch_hours(
    *,
    user: User,
    branch_id: int,
    weekday: int,
    is_closed: bool,
    open_time: time | None,
    close_time: time | None,
    trace_id: str = "",
) -> BranchHours:
    branch = require_branch_access(user, branch_id)
    _validate_weekday(weekday)
    if is_closed:
        open_time = None
        close_time = None
    else:
        if open_time is None or close_time is None:
            raise ValidationFailed(
                "حدد وقت الفتح والإغلاق",
                code="missing_hours",
                field_errors={"open_time": ["مطلوب"], "close_time": ["مطلوب"]},
            )
        # 00:00 means end of day (24:00). Reject overnight windows where close <= open otherwise.
        if close_time != time(0, 0) and close_time <= open_time:
            raise ValidationFailed(
                "وقت الإغلاق يجب أن يكون بعد وقت الفتح (00:00 تعني نهاية اليوم)",
                code="invalid_hours_range",
                field_errors={"close_time": ["وقت الإغلاق غير صالح"]},
            )

    hours, created = BranchHours.objects.update_or_create(
        branch=branch,
        weekday=weekday,
        defaults={
            "is_closed": is_closed,
            "open_time": open_time,
            "close_time": close_time,
            "updated_by": user,
            **(
                {"created_by": user}
                if not BranchHours.objects.filter(branch=branch, weekday=weekday).exists()
                else {}
            ),
        },
    )
    record_audit(
        actor=user,
        branch=branch,
        action=AuditAction.CREATE if created else AuditAction.UPDATE,
        resource_type="branch_hours",
        resource_id=hours.pk,
        summary=f"تحديث ساعات عمل الفرع لليوم {weekday}",
        changes={
            "weekday": weekday,
            "is_closed": is_closed,
            "open_time": open_time.isoformat() if open_time else None,
            "close_time": close_time.isoformat() if close_time else None,
        },
        trace_id=trace_id,
    )
    return hours


@transaction.atomic
def create_or_update_clinic(
    *,
    user: User,
    branch_id: int,
    name: str,
    clinic_id: int | None = None,
    display_order: int = 0,
    is_active: bool = True,
    trace_id: str = "",
) -> Clinic:
    branch = require_branch_access(user, branch_id)
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValidationFailed(
            "اسم العيادة مطلوب",
            code="invalid_clinic_name",
            field_errors={"name": ["أدخل اسم العيادة"]},
        )

    if clinic_id is not None:
        clinic = Clinic.objects.filter(pk=clinic_id, branch=branch).first()
        if clinic is None:
            raise NotFoundInBranch("العيادة غير موجودة", code="clinic_not_found")
        if Clinic.objects.filter(branch=branch, name=cleaned).exclude(pk=clinic.pk).exists():
            raise InvariantViolation("اسم العيادة مستخدم بالفعل", code="duplicate_clinic")
        clinic.name = cleaned
        clinic.display_order = display_order
        clinic.is_active = is_active
        clinic.updated_by = user
        clinic.save()
        action = AuditAction.UPDATE
    else:
        if Clinic.objects.filter(branch=branch, name=cleaned).exists():
            raise InvariantViolation("اسم العيادة مستخدم بالفعل", code="duplicate_clinic")
        clinic = Clinic.objects.create(
            branch=branch,
            name=cleaned,
            display_order=display_order,
            is_active=is_active,
            created_by=user,
            updated_by=user,
        )
        action = AuditAction.CREATE

    record_audit(
        actor=user,
        branch=branch,
        action=action,
        resource_type="clinic",
        resource_id=clinic.pk,
        summary=f"حفظ عيادة {clinic.name}",
        trace_id=trace_id,
    )
    return clinic


@transaction.atomic
def upsert_doctor_schedule(
    *,
    user: User,
    branch_id: int,
    doctor_id: int,
    weekday: int,
    start_time: time,
    end_time: time,
    clinic_id: int | None = None,
    break_start: time | None = None,
    break_end: time | None = None,
    trace_id: str = "",
) -> DoctorSchedule:
    branch = require_branch_access(user, branch_id)
    _validate_weekday(weekday)
    doctor = User.objects.filter(
        pk=doctor_id, is_active=True, role=RoleCode.DOCTOR, branches=branch
    ).first()
    if doctor is None:
        raise NotFoundInBranch("الطبيب غير موجود في هذا الفرع", code="doctor_not_found")

    if end_time != time(0, 0) and end_time <= start_time:
        raise ValidationFailed(
            "نهاية الدوام يجب أن تكون بعد البداية",
            code="invalid_hours_range",
            field_errors={"end_time": ["وقت الانتهاء غير صالح"]},
        )
    if (break_start is None) != (break_end is None):
        raise ValidationFailed(
            "حدد بداية ونهاية الاستراحة معاً",
            code="invalid_break",
            field_errors={"break_start": ["أدخل بداية ونهاية الاستراحة معاً"]},
        )
    if break_start is not None and break_end is not None:
        effective_end = time(23, 59) if end_time == time(0, 0) else end_time
        if break_end <= break_start or break_start < start_time or break_end > effective_end:
            raise ValidationFailed(
                "وقت الاستراحة يجب أن يكون داخل ساعات عمل الطبيب",
                code="invalid_break",
                field_errors={"break_start": ["الاستراحة خارج ساعات العمل"]},
            )

    clinic: Clinic | None = None
    if clinic_id is not None:
        clinic = Clinic.objects.filter(pk=clinic_id, branch=branch, is_active=True).first()
        if clinic is None:
            raise NotFoundInBranch("العيادة غير موجودة", code="clinic_not_found")

    sched, created = DoctorSchedule.objects.update_or_create(
        branch=branch,
        doctor=doctor,
        weekday=weekday,
        defaults={
            "clinic": clinic,
            "start_time": start_time,
            "end_time": end_time,
            "break_start": break_start,
            "break_end": break_end,
            "updated_by": user,
            **(
                {"created_by": user}
                if not DoctorSchedule.objects.filter(
                    branch=branch, doctor=doctor, weekday=weekday
                ).exists()
                else {}
            ),
        },
    )
    record_audit(
        actor=user,
        branch=branch,
        action=AuditAction.CREATE if created else AuditAction.UPDATE,
        resource_type="doctor_schedule",
        resource_id=sched.pk,
        summary=f"تحديث جدول {doctor.full_name} لليوم {weekday}",
        trace_id=trace_id,
    )
    return sched
