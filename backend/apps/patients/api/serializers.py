from __future__ import annotations

from datetime import date

from django.utils import timezone
from rest_framework import serializers

from apps.core.api.base import StrictSerializer
from apps.core.permissions_registry import P
from apps.insurance.api.serializers import bp_to_percent
from apps.patients.models import Gender, PayerType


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
    payer_type = serializers.ChoiceField(choices=PayerType.choices, required=False)
    company = serializers.IntegerField(required=False, allow_null=True)
    medical_card_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    card_expiry = serializers.DateField(required=False, allow_null=True)
    coverage_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True
    )


class PatientCreateSerializer(_PatientFields):
    branch = serializers.IntegerField(required=False)
    family_of = serializers.IntegerField(required=False, allow_null=True)
    shared_phone_confirmed = serializers.BooleanField(required=False, default=False)


class PatientUpdateSerializer(_PatientFields):
    shared_phone_confirmed = serializers.BooleanField(required=False, default=False)
    payer_change_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)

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


MEDICAL_FIELDS = (
    "allergies",
    "chronic_conditions",
    "current_medication",
    "is_pregnant",
    "is_smoker",
    "medical_notes",
)


def has_medical_alerts(p) -> bool:
    """A single flag for people who may not read the medical file: something is on record that
    the clinical team should see: allergies, chronic conditions, current medication (an
    anticoagulant changes what is safe), pregnancy. Smoking is left out on purpose: it is a
    lifestyle fact for the medical tab, not something that stops a procedure. No content."""
    return bool(p.allergies or p.chronic_conditions or p.current_medication or p.is_pregnant)


def mask_national_id(value: str | None) -> str | None:
    return None if not value else "*" * (len(value) - 4) + value[-4:]


def patient_out(p, user) -> dict:
    """Identity fields for anyone with patients.read. The full national ID and admin notes need
    patients.write; the medical block needs patients.medical (spec 03-roles)."""
    can_write = user.has_permission_code(P.PATIENTS_WRITE)
    out = {
        "id": p.pk,
        "file_number": p.file_number,
        "full_name": p.full_name,
        "branch": {"id": p.branch_id, "code": p.branch.code},
        "phone": p.phone,
        "phone_raw": p.phone_raw,
        "phone2": p.phone2,
        "phone2_raw": p.phone2_raw,
        "national_id": p.national_id if can_write else mask_national_id(p.national_id),
        "birth_date": p.birth_date.isoformat() if p.birth_date else None,
        "age": age_in_years(p.birth_date),
        "gender": p.gender,
        "address": p.address,
        "source": p.source,
        "family_of": p.family_of_id,
        "payer_type": p.payer_type,
        "company": None
        if p.company_id is None
        else {
            "id": p.company_id,
            "name": p.company.name,
            "is_active": p.company.is_active,
            "kind": p.company.kind,
        },
        "medical_card_number": p.medical_card_number,
        "card_expiry": p.card_expiry.isoformat() if p.card_expiry else None,
        "coverage_percent": bp_to_percent(p.coverage_percent_bp),
        "has_medical_alerts": has_medical_alerts(p),
        "can_read_medical": user.has_permission_code(P.PATIENTS_MEDICAL),
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }
    if can_write:
        out["notes"] = p.notes
    if out["can_read_medical"]:
        out.update({f: getattr(p, f) for f in MEDICAL_FIELDS})
    return out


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
        "company_name": p.company.name if p.company_id else None,
    }
