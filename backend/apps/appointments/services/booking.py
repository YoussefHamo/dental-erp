"""Booking, moving and status changes. One service per action, audit inside (ARCHITECTURE s3)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from django.db import IntegrityError, transaction

from apps.appointments.models import (
    CLINICAL_STATUSES,
    RELEASING,
    TRANSITIONS,
    Appointment,
    AppointmentSlot,
    Status,
    WaitlistEntry,
    WaitlistStatus,
)
from apps.appointments.services.schedule import (
    require_working,
    slot_starts,
    to_local,
    validate_times,
)
from apps.appointments.services.settings import require_enabled_duration
from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, User
from apps.core.permissions_registry import P
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit

CLOSED = frozenset({Status.DONE, Status.NOSHOW, Status.CANCELLED})
AUDITED = ("patient_id", "doctor_id", "start", "end", "reason", "status", "notes", "source")


def snapshot(a: Appointment) -> dict[str, Any]:
    return {
        "patient_id": a.patient_id,
        "doctor_id": a.doctor_id,
        "start": a.start.isoformat(),
        "end": a.end.isoformat(),
        "reason": a.reason,
        "status": a.status,
        "notes": a.notes,
        "source": a.source,
    }


def _minutes(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)


def _doctor_for_branch(doctor_id: int, branch_id: int) -> User:
    doctor = (
        User.objects.filter(
            pk=doctor_id, is_active=True, role__code="doctor", branches__id=branch_id
        )
        .distinct()
        .first()
    )
    if doctor is None:
        raise ValidationFailed(
            "That doctor does not work in this branch.",
            field_errors={"doctor": ["Not in this branch."]},
            code="doctor_not_in_branch",
        )
    return doctor


def _claim(appt: Appointment) -> None:
    """Take the doctor's 15-minute slots. The unique (doctor, slot) constraint is the lock: a
    second booking of any overlapping time loses here, whatever the timing."""
    rows = [
        AppointmentSlot(appointment=appt, doctor_id=appt.doctor_id, slot_start=s)
        for s in slot_starts(appt.start, appt.end)
    ]
    try:
        with transaction.atomic():
            AppointmentSlot.objects.bulk_create(rows)
    except IntegrityError as exc:
        raise InvariantViolation(
            "That doctor already has an appointment at that time.", code="slot_taken"
        ) from exc


def _release(appt: Appointment) -> None:
    AppointmentSlot.objects.filter(appointment=appt).delete()


def _lock(user: User, pk: int) -> Appointment:
    appt = for_user(Appointment.objects.select_for_update(of=("self",)), user).filter(pk=pk).first()
    if appt is None:
        raise NotFoundInBranch("Not found.")
    return appt


def _close_waiting_entries(user: User, appt: Appointment, ip: str | None) -> None:
    """A patient booked for the day they were waiting for is no longer waiting."""
    entries = WaitlistEntry.objects.select_for_update().filter(
        patient_id=appt.patient_id,
        branch_id=appt.branch_id,
        date=to_local(appt.start).date(),
        status=WaitlistStatus.WAITING,
    )
    for entry in entries:
        entry.status = WaitlistStatus.BOOKED
        entry.appointment = appt
        entry.updated_by = user
        entry.save()
        record_audit(
            action=AuditAction.UPDATE,
            actor=user,
            branch=entry.branch,
            object_type="waitlist_entry",
            object_id=entry.pk,
            before={"status": WaitlistStatus.WAITING},
            after={"status": entry.status, "appointment_id": appt.pk},
            ip=ip,
        )


@transaction.atomic
def create_appointment(
    *,
    user: User,
    patient,
    doctor_id: int,
    start: datetime,
    end: datetime,
    reason: str = "",
    notes: str = "",
    source: str = "",
    ip: str | None = None,
) -> Appointment:
    branch = patient.branch
    doctor = _doctor_for_branch(doctor_id, branch.pk)
    validate_times(start, end)
    require_enabled_duration(branch.pk, _minutes(start, end), branch.name_ar)
    require_working(doctor.pk, branch.pk, start, end)
    appt = Appointment.objects.create(
        branch=branch,
        patient=patient,
        doctor=doctor,
        start=start,
        end=end,
        reason=reason.strip(),
        notes=notes.strip(),
        source=source,
        status=Status.BOOKED,
        created_by=user,
        updated_by=user,
    )
    _claim(appt)
    _close_waiting_entries(user, appt, ip)
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="appointment",
        object_id=appt.pk,
        after=snapshot(appt),
        ip=ip,
    )
    return appt


@transaction.atomic
def update_appointment(
    *, user: User, appointment: Appointment, changes: dict[str, Any], ip: str | None = None
) -> Appointment:
    """Move (start/doctor), resize (end), or edit reason/notes."""
    appt = _lock(user, appointment.pk)
    if appt.status in CLOSED:
        raise InvariantViolation("This appointment is closed.", code="appointment_closed")
    before = snapshot(appt)
    if "reason" in changes:
        appt.reason = changes["reason"].strip()
    if "notes" in changes:
        appt.notes = changes["notes"].strip()
    retime = {"start", "end", "doctor_id"} & set(changes)
    if retime:
        if "doctor_id" in changes and changes["doctor_id"] != appt.doctor_id:
            appt.doctor = _doctor_for_branch(changes["doctor_id"], appt.branch_id)
        appt.start = changes.get("start", appt.start)
        appt.end = changes.get("end", appt.end)
        validate_times(appt.start, appt.end)
        require_enabled_duration(
            appt.branch_id, _minutes(appt.start, appt.end), appt.branch.name_ar
        )
        require_working(appt.doctor_id, appt.branch_id, appt.start, appt.end)
        if appt.status not in RELEASING:
            _release(appt)
            _claim(appt)
    after = snapshot(appt)
    if before == after:
        return appt
    appt.updated_by = user
    appt.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=appt.branch,
        object_type="appointment",
        object_id=appt.pk,
        before={k: v for k, v in before.items() if before[k] != after[k]},
        after={k: v for k, v in after.items() if before[k] != after[k]},
        ip=ip,
    )
    return appt


@transaction.atomic
def set_status(
    *, user: User, appointment: Appointment, status: str, ip: str | None = None
) -> Appointment:
    appt = _lock(user, appointment.pk)
    if status not in Status.values or status not in TRANSITIONS[appt.status]:
        raise InvariantViolation(
            f"An appointment that is {appt.status} cannot become {status}.",
            code="invalid_transition",
            details={"from": appt.status, "to": status},
        )
    if status in CLINICAL_STATUSES and not user.has_permission_code(P.APPOINTMENTS_COMPLETE):
        raise PermissionDeniedForRole(
            "Only the clinical team can start or finish a visit.", code="clinical_status_only"
        )
    before = snapshot(appt)
    if appt.status == Status.POSTPONED and status == Status.BOOKED:
        if appt.postponed_to_id and (
            not Appointment.objects.filter(
                pk=appt.postponed_to_id, status__in=(Status.CANCELLED, Status.NOSHOW)
            ).exists()
        ):
            raise InvariantViolation(
                "This visit was postponed to a new time that is still active. "
                "Cancel the new one first.",
                code="replacement_is_live",
            )
        require_working(appt.doctor_id, appt.branch_id, appt.start, appt.end)
        appt.status = status
        _claim(appt)  # the old time may have been taken meanwhile: 409 slot_taken
    else:
        appt.status = status
        if status in RELEASING:
            _release(appt)
    appt.updated_by = user
    appt.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=appt.branch,
        object_type="appointment",
        object_id=appt.pk,
        before={"status": before["status"]},
        after={"status": appt.status},
        ip=ip,
    )
    return appt


@transaction.atomic
def postpone(
    *,
    user: User,
    appointment: Appointment,
    start: datetime,
    end: datetime,
    doctor_id: int | None = None,
    ip: str | None = None,
) -> tuple[Appointment, Appointment]:
    """Postpone always lands somewhere: the old visit is marked postponed and the replacement is
    booked in the same transaction. If the new slot is refused, nothing changes."""
    old = _lock(user, appointment.pk)
    if Status.POSTPONED not in TRANSITIONS[old.status]:
        raise InvariantViolation(
            f"An appointment that is {old.status} cannot be postponed.",
            code="invalid_transition",
            details={"from": old.status, "to": Status.POSTPONED},
        )
    if (start, end) == (old.start, old.end) and (doctor_id in (None, old.doctor_id)):
        raise ValidationFailed(
            "Pick a different time for the postponed visit.",
            field_errors={"start": ["Same time."]},
            code="postpone_same_time",
        )
    before = {"status": old.status}
    old.status = Status.POSTPONED
    old.updated_by = user
    _release(old)
    old.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=old.branch,
        object_type="appointment",
        object_id=old.pk,
        before=before,
        after={"status": old.status},
        ip=ip,
    )
    new = create_appointment(
        user=user,
        patient=old.patient,
        doctor_id=doctor_id or old.doctor_id,
        start=start,
        end=end,
        reason=old.reason,
        notes=old.notes,
        ip=ip,
    )
    old.postponed_to = new
    old.save()
    return old, new
