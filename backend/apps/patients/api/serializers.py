"""Patient API serializers."""

from __future__ import annotations

from rest_framework import serializers

from apps.core.api.serializers import StrictSerializer
from apps.patients.models import Patient


class PatientCreateSerializer(StrictSerializer):
    branch = serializers.IntegerField(min_value=1)
    full_name = serializers.CharField(max_length=200)
    phone = serializers.CharField(max_length=40)
    allow_duplicate_phone = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class PatientOutSerializer(serializers.ModelSerializer):
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = Patient
        fields = ["id", "branch", "branch_code", "file_number", "full_name", "phone", "notes"]
