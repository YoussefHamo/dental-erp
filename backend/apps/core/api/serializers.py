from __future__ import annotations

from rest_framework import serializers

from apps.core.api.base import StrictSerializer
from apps.core.models import AuditLog, Branch, Role, User


class LoginInSerializer(StrictSerializer):
    identifier = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class BranchOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "code", "name_ar", "name_en", "is_active"]
        read_only_fields = fields


class RoleOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["code", "name_ar", "name_en", "all_branches"]
        read_only_fields = fields


class MeOutSerializer(serializers.ModelSerializer):
    role = RoleOutSerializer(read_only=True)
    permissions = serializers.SerializerMethodField()
    branches = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "employee_id", "full_name", "email", "role", "permissions", "branches"]
        read_only_fields = fields

    def get_permissions(self, user: User) -> list[str]:
        return sorted(user.permission_codes())

    def get_branches(self, user: User) -> list[dict]:
        from apps.core.selectors import branches_for_user

        return BranchOutSerializer(branches_for_user(user), many=True).data


class AuditLogOutSerializer(serializers.ModelSerializer):
    actor_employee_id = serializers.CharField(source="actor.employee_id", default=None)
    branch_code = serializers.CharField(source="branch.code", default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "timestamp",
            "actor_employee_id",
            "role_at_time",
            "branch_code",
            "action",
            "object_type",
            "object_id",
            "before",
            "after",
            "reason",
        ]
        read_only_fields = fields
