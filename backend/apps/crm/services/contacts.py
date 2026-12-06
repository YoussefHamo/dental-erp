"""Logging a contact (docs/spec/crm.md).

A contact is a fact about one branch: who was called, on which channel, and what came of it. The
patient it names is the centre-wide file, so two branches can both log a contact against the same
person and neither can read the other's row.
"""

from __future__ import annotations

from django.db import transaction

from apps.appointments.models import Appointment
from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, Branch, User
from apps.core.permissions_registry import P
from apps.core.services.audit import record_audit
from apps.crm.models import CALL_CHANNELS, WRITTEN_CHANNELS, Complaint, ContactLog
from apps.crm.selectors import branch_for_crm
from apps.patients.models import Patient


def require_branch(user: User, branch_id: int | None) -> Branch:
    branch = branch_for_crm(user, branch_id)
    if branch is None:
        raise NotFoundInBranch("Not found.")
    return branch


def require_channel(user: User, channel: str) -> None:
    """The call centre logs calls, moderation logs the written channels, the manager any.

    Enforced by capability, not by title: a person given `crm.callcentre` may log a call and
    nothing else, and the refusal names the channel so the screen can say which one.
    """
    if channel in CALL_CHANNELS:
        allowed = user.has_permission_code(P.CRM_CALL_CENTRE)
    elif channel in WRITTEN_CHANNELS:
        allowed = user.has_permission_code(P.CRM_MODERATION)
    else:
        raise ValidationFailed(
            "Unknown channel.", field_errors={"channel": ["invalid"]}, code="crm_channel_invalid"
        )
    if not allowed:
        raise PermissionDeniedForRole("الشات ده مش من صلاحيتك.", code="crm_channel_not_allowed")


def require_complaint_right(user: User) -> None:
    if not user.has_permission_code(P.CRM_COMPLAINT_MANAGE):
        raise PermissionDeniedForRole("الشكاوى مش من صلاحيتك.", code="crm_complaint_not_allowed")


def patient_or_404(patient_id: int) -> Patient:
    patient = Patient.objects.filter(pk=patient_id).first()
    if patient is None:
        raise NotFoundInBranch("Not found.")
    return patient


def _appointment(branch: Branch, appointment_id: int, patient: Patient) -> Appointment:
    """A contact may point at a visit only in its own branch, and only one made for the patient the
    contact is about: a Miami call cannot produce an Alexandria visit, and one patient's call cannot
    claim another patient's booking."""
    appt = Appointment.objects.filter(pk=appointment_id, branch=branch).first()
    if appt is None:
        raise NotFoundInBranch("Not found.")
    if appt.patient_id != patient.pk:
        raise ValidationFailed(
            "الحجز ده لمريض تاني.",
            field_errors={"appointment": ["other_patient"]},
            code="crm_appointment_patient",
        )
    return appt


def _complaint(branch: Branch, complaint_id: int) -> Complaint:
    row = Complaint.objects.filter(pk=complaint_id, branch=branch).first()
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


def _snapshot(row: ContactLog) -> dict:
    return {
        "patient": row.patient_id,
        "channel": row.channel,
        "direction": row.direction,
        "outcome": row.outcome,
        "note": row.note,
        "appointment": row.appointment_id,
        "complaint": row.complaint_id,
    }


@transaction.atomic
def log_contact(
    *,
    user: User,
    patient_id: int,
    channel: str,
    direction: str,
    outcome: str,
    note: str = "",
    branch_id: int | None = None,
    appointment_id: int | None = None,
    complaint_id: int | None = None,
    ip: str | None = None,
) -> ContactLog:
    branch = require_branch(user, branch_id)
    require_channel(user, channel)
    if direction not in ("in", "out"):
        raise ValidationFailed(
            "Unknown direction.", field_errors={"direction": ["invalid"]}, code="crm_direction"
        )
    if outcome == "complaint" and complaint_id is None:
        raise InvariantViolation(
            "الشكوى بتتسجل في قائمة الشكاوى الأول.", code="crm_complaint_required"
        )
    if outcome == "booking" and appointment_id is None:
        raise InvariantViolation("الحجز بيتسجل من شاشة المواعيد.", code="crm_booking_required")
    patient = patient_or_404(patient_id)
    appt = _appointment(branch, appointment_id, patient) if appointment_id else None
    complaint = _complaint(branch, complaint_id) if complaint_id else None
    row = ContactLog.objects.create(
        branch=branch,
        patient=patient,
        channel=channel,
        direction=direction,
        outcome=outcome,
        note=note.strip()[:1000],
        appointment=appt,
        complaint=complaint,
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="crm_contact",
        object_id=row.pk,
        after=_snapshot(row),
        reason=row.note,
        ip=ip,
    )
    return row
