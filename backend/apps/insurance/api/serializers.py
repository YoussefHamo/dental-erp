from __future__ import annotations

from rest_framework import serializers

from apps.billing.api.serializers import EgpField
from apps.core.api.base import StrictSerializer
from apps.core.permissions_registry import P
from apps.insurance.models import Company


class CompanyCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120)
    is_active = serializers.BooleanField(required=False, default=True)
    contract_start = serializers.DateField(required=False, allow_null=True, default=None)
    contract_end = serializers.DateField(required=False, allow_null=True, default=None)
    contact = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class CompanyUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120, required=False)
    is_active = serializers.BooleanField(required=False)
    contract_start = serializers.DateField(required=False, allow_null=True)
    contract_end = serializers.DateField(required=False, allow_null=True)
    contact = serializers.CharField(max_length=300, required=False, allow_blank=True)


class CompanyPriceSerializer(StrictSerializer):
    procedure = serializers.IntegerField()
    branch = serializers.IntegerField()
    grade = serializers.CharField(max_length=20)
    amount = EgpField()
    effective_from = serializers.DateField()


def company_out(c: Company, user) -> dict:
    """Full record for companies.read; id, name and active flag only for the registration picker
    (companies.pick), so reception never reads contact or contract terms."""
    row = {"id": c.pk, "name": c.name, "is_active": c.is_active}
    if user.has_permission_code(P.COMPANIES_READ):
        row |= {
            "contract_start": c.contract_start.isoformat() if c.contract_start else None,
            "contract_end": c.contract_end.isoformat() if c.contract_end else None,
            "contact": c.contact,
        }
    return row
