"""Chart reads. Branch scoping comes from core.selectors, never from the view."""

from __future__ import annotations

from django.db.models import QuerySet

from apps.chart.models import (
    Dentition,
    ProcedureType,
    ToothConditionRow,
    ToothEntry,
    TreatmentPlan,
    UndoRequest,
    UndoStatus,
)
from apps.core.models import User
from apps.core.selectors import for_user


def entries_for_patient(user: User, patient_id: int, dentition: str | None = None) -> QuerySet:
    qs = ToothEntry.objects.select_related(
        # The row's own patient, its company and the book price are read for the claim colour on
        # every entry: joined here, the chart does not ask for them again per row.
        "patient__company",
        "procedure_type__billing_procedure",
        "doctor",
    ).filter(patient_id=patient_id)
    if dentition in Dentition.values:
        qs = qs.filter(dentition=dentition)
    return for_user(qs, user).order_by("tooth", "created_at")


def attach_latest_undo(entries) -> None:
    """Give every entry its newest undo in one query.

    The chart draws the undo on the row, so the list used to ask once per procedure. Reading them
    all here and handing each entry its own row keeps the list at a fixed cost (reviewer, 7 Dec).
    """
    entries = list(entries)
    ids = [entry.pk for entry in entries]
    if not ids:
        return
    latest: dict[int, UndoRequest] = {}
    for undo in (
        UndoRequest.objects.filter(entry_id__in=ids)
        .exclude(status=UndoStatus.CANCELLED)
        .select_related("requested_by", "decided_by", "entry__procedure_type")
        .order_by("entry_id", "-requested_at", "-pk")
    ):
        # Newest first per entry, so the first row seen for an entry is its newest undo.
        latest.setdefault(undo.entry_id, undo)
    for entry in entries:
        entry._latest_undo = latest.get(entry.pk)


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
