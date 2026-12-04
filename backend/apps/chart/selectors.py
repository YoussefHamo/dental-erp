"""Chart reads. Branch scoping comes from core.selectors, never from the view."""

from __future__ import annotations

from django.db.models import QuerySet

from apps.chart.models import (
    Dentition,
    ProcedureType,
    ToothConditionRow,
    ToothEntry,
    TreatmentPlan,
)
from apps.core.models import User
from apps.core.selectors import for_user


def entries_for_patient(user: User, patient_id: int, dentition: str | None = None) -> QuerySet:
    qs = ToothEntry.objects.select_related("procedure_type", "doctor").filter(patient_id=patient_id)
    if dentition in Dentition.values:
        qs = qs.filter(dentition=dentition)
    return for_user(qs, user).order_by("tooth", "created_at")


def conditions_for_patient(user: User, patient_id: int) -> QuerySet:
    qs = ToothConditionRow.objects.filter(patient_id=patient_id)
    return for_user(qs, user).order_by("tooth")


def plans_for_patient(user: User, patient_id: int) -> QuerySet:
    qs = (
        TreatmentPlan.objects.select_related("doctor", "accepted_by")
        .prefetch_related("entries__procedure_type")
        .filter(patient_id=patient_id)
    )
    return for_user(qs, user).order_by("-created_at")


def active_procedure_types() -> QuerySet:
    return ProcedureType.objects.filter(is_active=True).order_by("sort", "code")
