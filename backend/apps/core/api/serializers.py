"""Core API serializers with strict unknown-key rejection."""

from __future__ import annotations

from rest_framework import serializers

from apps.core.models import Branch, User


class StrictSerializer(serializers.Serializer):
    """Rejects unexpected keys at the API boundary."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data.keys()) - set(self.fields.keys())
            if unknown:
                raise serializers.ValidationError({k: ["حقل غير معروف"] for k in sorted(unknown)})
        return super().to_internal_value(data)


class LoginInSerializer(StrictSerializer):
    identifier = serializers.CharField(max_length=100, trim_whitespace=True)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


class BranchOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "code", "name_ar", "name_en"]


class MeOutSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    employee_id = serializers.CharField()
    username = serializers.CharField()
    full_name = serializers.CharField()
    role = serializers.CharField()
    permissions = serializers.ListField(child=serializers.CharField())
    branches = BranchOutSerializer(many=True)

    @classmethod
    def from_user(cls, user: User) -> dict:
        branch_ids = user.allowed_branch_ids()
        branches = Branch.objects.filter(id__in=branch_ids, is_active=True).order_by("code")
        return cls(
            {
                "id": user.pk,
                "employee_id": user.employee_id,
                "username": user.username,
                "full_name": user.full_name,
                "role": user.role,
                "permissions": sorted(user.permission_codes()),
                "branches": branches,
            }
        ).data
