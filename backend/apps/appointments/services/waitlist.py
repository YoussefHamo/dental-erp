"""The daily waitlist: first in, first served, with a visible order number (spec 04)."""

from __future__ import annotations

from datetime import date, datetime

from django.db import IntegrityError, transaction

from apps.appointments.models import WaitlistEntry, WaitlistStatus
from apps.appointments.services import booking
from apps.appointments.services.schedule import to_local
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit


def _entry_snapshot(e: WaitlistEntry) -> dict:
    return {
        "patient_id": e.patient_id,
        "date": e.date.isoformat(),
        "preferred_doctor_id": e.preferred_doctor_id,
        "note": e.note,
        "status": e.status,
    }


@transaction.atomic
def add_to_waitlist(
    *,
    user: User,
    patient,
    day: date,
    preferred_doctor_id: int | None = None,
    note: str = "",
    ip: str | None = None,
) -> WaitlistEntry:
    if preferred_doctor_id is not None:
        booking._doctor_for_branch(preferred_doctor_id, patient.branch_id)
    try:
        with transaction.atomic():
            entry = WaitlistEntry.objects.create(
                branch=patient.branch,
                patient=patient,
                date=day,
                preferred_doctor_id=preferred_doctor_id,
                note=note.strip(),
                created_by=user,
                updated_by=user,
            )
    except IntegrityError as exc:
        raise InvariantViolation(
            "This patient is already on that day's waitlist.", code="already_waiting"
        ) from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=entry.branch,
        object_type="waitlist_entry",
        object_id=entry.pk,
        after=_entry_snapshot(entry),
        ip=ip,
    )
    return entry


def _lock(user: User, pk: int) -> WaitlistEntry:
    entry = (
        for_user(WaitlistEntry.objects.select_for_update(of=("self",)), user)
        .select_related("patient", "branch")
        .filter(pk=pk)
        .first()
    )
    if entry is None:
        raise NotFoundInBranch("Not found.")
    if entry.status != WaitlistStatus.WAITING:
        raise InvariantViolation("This entry is no longer waiting.", code="not_waiting")
    return entry


@transaction.atomic
def remove_from_waitlist(*, user: User, entry: WaitlistEntry, ip: str | None = None) -> None:
    entry = _lock(user, entry.pk)
    before = _entry_snapshot(entry)
    entry.status = WaitlistStatus.REMOVED
    entry.updated_by = user
    entry.save()
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=entry.branch,
        object_type="waitlist_entry",
        object_id=entry.pk,
        before={"status": before["status"]},
        after={"status": entry.status},
        ip=ip,
    )


@transaction.atomic
def promote(
    *,
    user: User,
    entry: WaitlistEntry,
    doctor_id: int,
    start: datetime,
    end: datetime,
    reason: str = "",
    ip: str | None = None,
):
    """Turn a waiting entry into a booking. Either both happen or neither: if the slot is taken
    the person stays on the list."""
    entry = _lock(user, entry.pk)
    if to_local(start).date() != entry.date:
        raise ValidationFailed(
            "The slot must be on the day the patient is waiting for.",
            field_errors={"start": ["Wrong day."]},
            code="wrong_day",
        )
    appt = booking.create_appointment(
        user=user,
        patient=entry.patient,
        doctor_id=doctor_id,
        start=start,
        end=end,
        reason=reason or entry.note,
        ip=ip,
    )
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
    return appt
