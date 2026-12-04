"""Chart writes: record a procedure on a tooth, change its status, set the tooth's own state."""

from __future__ import annotations

import re

from django.db import transaction

from apps.chart.models import (
    Dentition,
    ProcedureStatus,
    ProcedureType,
    Surface,
    ToothCondition,
    ToothConditionRow,
    ToothEntry,
)
from apps.core.errors import PermissionDeniedForRole, ValidationFailed
from apps.core.models import User
from apps.core.permissions_registry import P, RoleCode
from apps.core.services.audit import record_audit
from apps.patients.models import Patient

# Teeth per quadrant: permanent 1-8, primary A-E (5).
_TEETH_PER_QUADRANT = {Dentition.PERMANENT: 8, Dentition.PRIMARY: 5}
_QUADRANTS = {Dentition.PERMANENT: (1, 2, 3, 4), Dentition.PRIMARY: (5, 6, 7, 8)}


def check_tooth(dentition: str, tooth: str) -> str:
    """FDI check: the quadrant must belong to the dentition and the tooth number must exist."""
    if dentition not in _TEETH_PER_QUADRANT:
        raise ValidationFailed("Unknown dentition.", code="bad_dentition")
    # ASCII only: Python's isdigit() also accepts Arabic-Indic digits, which no tooth has.
    if not isinstance(tooth, str) or re.fullmatch(r"[1-8][1-8]", tooth) is None:
        raise ValidationFailed("Tooth must be two ASCII digits.", code="bad_tooth")
    quadrant, number = int(tooth[0]), int(tooth[1])
    if quadrant not in _QUADRANTS[dentition] or not 1 <= number <= _TEETH_PER_QUADRANT[dentition]:
        raise ValidationFailed("No such tooth.", code="bad_tooth")
    return tooth


def _require_doctor_for_completion(user: User) -> None:
    """Spec 04: only the doctor marks a procedure Completed."""
    if not user.has_permission_code(P.CHART_COMPLETE) or user.role.code != RoleCode.DOCTOR:
        raise PermissionDeniedForRole("Only the doctor marks a procedure completed.")


@transaction.atomic
def record_entry(
    *,
    user: User,
    patient: Patient,
    dentition: str,
    tooth: str,
    procedure_type_id: int,
    surface: str = Surface.WHOLE,
    status: str = ProcedureStatus.PLANNED,
    note: str = "",
    ip: str | None = None,
) -> ToothEntry:
    check_tooth(dentition, tooth)
    if status not in ProcedureStatus.values:
        raise ValidationFailed("Unknown status.", code="bad_status")
    if status in (ProcedureStatus.COMPLETED, ProcedureStatus.COMPLETED_OUTSIDE):
        _require_doctor_for_completion(user)
    if surface not in Surface.values:
        raise ValidationFailed("Unknown surface.", code="bad_surface")
    procedure_type = ProcedureType.objects.filter(pk=procedure_type_id, is_active=True).first()
    if procedure_type is None:
        raise ValidationFailed("Unknown procedure type.", code="bad_procedure_type")
    entry = ToothEntry.objects.create(
        patient=patient,
        branch_id=patient.branch_id,
        dentition=dentition,
        tooth=tooth,
        procedure_type=procedure_type,
        surface=surface,
        status=status,
        # The treating doctor is recorded when a doctor records it; an owner or manager planning
        # a procedure does not become its doctor.
        doctor=user if user.role.code == RoleCode.DOCTOR else None,
        note=note[:300],
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action="chart.entry.create",
        actor=user,
        branch=patient.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        after={
            "patient": patient.pk,
            "dentition": dentition,
            "tooth": tooth,
            "procedure_type": procedure_type.code,
            "surface": surface,
            "status": status,
        },
        ip=ip,
    )
    return entry


@transaction.atomic
def set_entry_status(
    *, user: User, entry: ToothEntry, status: str, ip: str | None = None
) -> ToothEntry:
    if status not in ProcedureStatus.values:
        raise ValidationFailed("Unknown status.", code="bad_status")
    # Leaving Completed is the doctor's call too: the undo path (reception, manager, owner) is
    # slice 4. Until then only the doctor moves an entry out of a completed status.
    if status in (ProcedureStatus.COMPLETED, ProcedureStatus.COMPLETED_OUTSIDE) or entry.status in (
        ProcedureStatus.COMPLETED,
        ProcedureStatus.COMPLETED_OUTSIDE,
    ):
        _require_doctor_for_completion(user)
    before = entry.status
    if before == status:
        return entry
    entry.status = status
    entry.updated_by = user
    entry.save(update_fields=["status", "updated_by", "updated_at"])
    record_audit(
        action="chart.entry.status",
        actor=user,
        branch=entry.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        before={"status": before},
        after={"status": status},
        ip=ip,
    )
    return entry


@transaction.atomic
def set_tooth_condition(
    *,
    user: User,
    patient: Patient,
    dentition: str,
    tooth: str,
    condition: str,
    ip: str | None = None,
) -> ToothConditionRow | None:
    """Set the tooth's own state. An empty condition clears it (soft delete)."""
    check_tooth(dentition, tooth)
    if condition and condition not in ToothCondition.values:
        raise ValidationFailed("Unknown tooth condition.", code="bad_condition")
    existing = ToothConditionRow.objects.filter(patient=patient, tooth=tooth).first()
    if not condition:
        if existing is not None:
            existing.updated_by = user
            existing.delete()
            record_audit(
                action="chart.tooth.clear",
                actor=user,
                branch=patient.branch,
                object_type="chart.ToothConditionRow",
                object_id=existing.pk,
                before={"condition": existing.condition},
                ip=ip,
            )
        return None
    if existing is None:
        row = ToothConditionRow.objects.create(
            patient=patient,
            branch_id=patient.branch_id,
            dentition=dentition,
            tooth=tooth,
            condition=condition,
            created_by=user,
            updated_by=user,
        )
        before = None
    else:
        row, before = existing, existing.condition
        if before != condition:
            row.condition = condition
            row.dentition = dentition
            row.updated_by = user
            row.save(update_fields=["condition", "dentition", "updated_by", "updated_at"])
    record_audit(
        action="chart.tooth.set",
        actor=user,
        branch=patient.branch,
        object_type="chart.ToothConditionRow",
        object_id=row.pk,
        before={"condition": before} if before else None,
        after={"condition": condition},
        ip=ip,
    )
    return row
