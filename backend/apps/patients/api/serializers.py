from __future__ import annotations

from datetime import date

from django.utils import timezone
from rest_framework import serializers

from apps.core.api.base import StrictSerializer
from apps.patients.models import Gender


class _PatientFields(StrictSerializer):
    full_name = serializers.CharField(max_length=120, trim_whitespace=True)
    phone_raw = serializers.CharField(max_length=40)
    phone2_raw = serializers.CharField(max_length=40, required=False, allow_blank=True)
    national_id = serializers.CharField(
        max_length=20, required=False, allow_blank=True, allow_null=True
    )
    birth_date = serializers.DateField(required=False, allow_null=True)
    gender = serializers.ChoiceField(choices=Gender.choices)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    source = serializers.CharField(max_length=120, required=False, allow_blank=True)
    allergies = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    chronic_conditions = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    current_medication = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    is_pregnant = serializers.BooleanField(required=False, allow_null=True)
    is_smoker = serializers.BooleanField(required=False, allow_null=True)
    medical_notes = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=4000, required=False, allow_blank=True)


class PatientCreateSerializer(_PatientFields):
    branch = serializers.IntegerField(required=False)
    family_of = serializers.IntegerField(required=False, allow_null=True)
    shared_phone_confirmed = serializers.BooleanField(required=False, default=False)


class PatientUpdateSerializer(_PatientFields):
    shared_phone_confirmed = serializers.BooleanField(required=False, default=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = False  # PATCH: only the keys that were sent


class PatientDeleteSerializer(StrictSerializer):
    reason = serializers.CharField(max_length=300, allow_blank=True, required=False, default="")


def age_in_years(born: date | None, today: date | None = None) -> int | None:
    if born is None:
        return None
    today = today or timezone.localdate()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def patient_out(p) -> dict:
    return {
        "id": p.pk,
        "file_number": p.file_number,
        "full_name": p.full_name,
        "branch": {"id": p.branch_id, "code": p.branch.code},
        "phone": p.phone,
        "phone_raw": p.phone_raw,
        "phone2": p.phone2,
        "phone2_raw": p.phone2_raw,
        "national_id": p.national_id,
        "birth_date": p.birth_date.isoformat() if p.birth_date else None,
        "age": age_in_years(p.birth_date),
        "gender": p.gender,
        "address": p.address,
        "source": p.source,
        "family_of": p.family_of_id,
        "allergies": p.allergies,
        "chronic_conditions": p.chronic_conditions,
        "current_medication": p.current_medication,
        "is_pregnant": p.is_pregnant,
        "is_smoker": p.is_smoker,
        "medical_notes": p.medical_notes,
        "notes": p.notes,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


def patient_row(p) -> dict:
    """The compact row the search screen needs."""
    return {
        "id": p.pk,
        "file_number": p.file_number,
        "full_name": p.full_name,
        "branch": {"id": p.branch_id, "code": p.branch.code},
        "phone": p.phone,
        "age": age_in_years(p.birth_date),
        "gender": p.gender,
    }
