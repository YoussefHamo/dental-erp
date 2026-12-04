from __future__ import annotations

from rest_framework import serializers

from apps.chart.models import (
    Dentition,
    ProcedureStatus,
    ProcedureType,
    Surface,
    ToothCondition,
    ToothConditionRow,
    ToothEntry,
    TreatmentPlan,
)
from apps.insurance.services.approvals import claim_status_of


class EntryCreateSerializer(serializers.Serializer):
    dentition = serializers.ChoiceField(choices=Dentition.choices)
    tooth = serializers.CharField(max_length=2)
    procedure_type = serializers.IntegerField()
    surface = serializers.ChoiceField(choices=Surface.choices, required=False)
    status = serializers.ChoiceField(choices=ProcedureStatus.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    plan = serializers.IntegerField(required=False, allow_null=True)


class EntryStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ProcedureStatus.choices)


class ToothConditionSerializer(serializers.Serializer):
    dentition = serializers.ChoiceField(choices=Dentition.choices)
    tooth = serializers.CharField(max_length=2)
    condition = serializers.ChoiceField(
        choices=ToothCondition.choices, required=False, allow_blank=True
    )


def type_out(t: ProcedureType) -> dict:
    return {"id": t.pk, "code": t.code, "name_ar": t.name_ar, "color": t.color, "sort": t.sort}


def entry_out(e: ToothEntry) -> dict:
    return {
        "id": e.pk,
        "dentition": e.dentition,
        "tooth": e.tooth,
        "procedure_type": type_out(e.procedure_type),
        "surface": e.surface,
        "status": e.status,
        "doctor": {"id": e.doctor_id, "name": e.doctor.full_name} if e.doctor_id else None,
        "note": e.note,
        # The claim colour next to the procedure (spec 04): none, requested, partial, approved,
        # rejected. Cash patients have none.
        "claim_status": claim_status_of(e),
        "created_at": e.created_at.isoformat(),
    }


class PlanCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


def plan_out(p: TreatmentPlan) -> dict:
    entries = list(p.entries.all())
    return {
        "id": p.pk,
        "title": p.title,
        "status": p.status,
        "note": p.note,
        "doctor": {"id": p.doctor_id, "name": p.doctor.full_name} if p.doctor_id else None,
        "accepted_at": p.accepted_at.isoformat() if p.accepted_at else None,
        "accepted_by": (
            {"id": p.accepted_by_id, "name": p.accepted_by.full_name} if p.accepted_by_id else None
        ),
        "created_at": p.created_at.isoformat(),
        "entries": [entry_out(e) for e in entries],
        "summary": {
            "count": len(entries),
            "teeth": sorted({e.tooth for e in entries}),
            "types": sorted({e.procedure_type.name_ar for e in entries}),
        },
    }


def condition_out(c: ToothConditionRow) -> dict:
    return {"id": c.pk, "dentition": c.dentition, "tooth": c.tooth, "condition": c.condition}
