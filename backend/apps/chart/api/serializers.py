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
)


class EntryCreateSerializer(serializers.Serializer):
    dentition = serializers.ChoiceField(choices=Dentition.choices)
    tooth = serializers.CharField(max_length=2)
    procedure_type = serializers.IntegerField()
    surface = serializers.ChoiceField(choices=Surface.choices, required=False)
    status = serializers.ChoiceField(choices=ProcedureStatus.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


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
        "created_at": e.created_at.isoformat(),
    }


def condition_out(c: ToothConditionRow) -> dict:
    return {"id": c.pk, "dentition": c.dentition, "tooth": c.tooth, "condition": c.condition}
