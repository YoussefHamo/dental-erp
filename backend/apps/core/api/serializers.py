from __future__ import annotations

from rest_framework import serializers

from apps.core.api.base import StrictSerializer
from apps.core.audit_redaction import redact
from apps.core.models import AuditLog, Branch, Role, User, UserPermission


class LoginInSerializer(StrictSerializer):
    identifier = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class BranchOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "code", "name_ar", "name_en", "address", "phone", "is_active"]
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
    default_branch_id = serializers.SerializerMethodField()
    money_own_shift = serializers.SerializerMethodField()
    can_edit_money = serializers.SerializerMethodField()
    can_override_close = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "employee_id",
            "full_name",
            "email",
            "role",
            "permissions",
            "branches",
            "default_branch_id",
            "money_own_shift",
            "can_edit_money",
            "can_override_close",
            "must_change_password",
        ]
        read_only_fields = fields

    def get_permissions(self, user: User) -> list[str]:
        return sorted(user.permission_codes())

    def get_money_own_shift(self, user: User) -> bool:
        """Whether this person's money lists answer for their own shifts (MONEY-RULES 38).

        The screens read this one answer instead of re-deriving the rule from the permission list:
        the owner holds every permission and is never narrowed, so `money.own_shift` alone would
        say the wrong thing about the owner."""
        from apps.billing.selectors import scoped_to_own_shifts

        return scoped_to_own_shifts(user)

    def get_can_override_close(self, user: User) -> bool:
        """Whether this person may close a drawer that still owes money, with a written reason.

        The same answer the shift carries, from one place: the screen shows the reason box or the
        "ask a manager" line, never a guess from a role code."""
        from apps.billing.services.shifts import can_override_close

        return can_override_close(user)

    def get_can_edit_money(self, user: User) -> bool:
        """Whether this person may change a money amount; the screens show the rest read-only."""
        return user.has_permission_code("money.edit")

    def get_default_branch_id(self, user: User) -> int | None:
        """The branch the day opens on when the person has not chosen one (selectors.py)."""
        from apps.core.selectors import default_branch_for

        branch = default_branch_for(user)
        return branch.pk if branch else None

    def get_branches(self, user: User) -> list[dict]:
        from apps.core.selectors import branches_for_user

        return BranchOutSerializer(branches_for_user(user), many=True).data


class AuditLogOutSerializer(serializers.ModelSerializer):
    actor_employee_id = serializers.CharField(source="actor.employee_id", default=None)
    actor_name = serializers.CharField(source="actor.full_name", default=None)
    role_name = serializers.SerializerMethodField()
    branch_code = serializers.CharField(source="branch.code", default=None)

    def get_role_name(self, obj) -> str:
        """The Arabic name of the role held at the time, from the one role catalogue."""
        cache = self.context.setdefault("_role_names", {})
        code = obj.role_at_time
        if not code:
            return ""
        if code not in cache:
            from apps.core.models import Role

            role = Role.objects.filter(code=code).values_list("name_ar", flat=True).first()
            cache[code] = role or code
        return cache[code]

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "timestamp",
            "actor_employee_id",
            "actor_name",
            "role_at_time",
            "role_name",
            "branch_code",
            "action",
            "object_type",
            "object_id",
            "before",
            "after",
            "reason",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = self.context["request"].user
        for key in ("before", "after"):
            data[key] = redact(instance.object_type, data[key], user)
        return data


class BranchCreateInSerializer(StrictSerializer):
    code = serializers.RegexField(r"^[A-Z]{2}$", max_length=2)
    name_ar = serializers.CharField(max_length=120)
    name_en = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    address = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")


class BranchUpdateInSerializer(StrictSerializer):
    name_ar = serializers.CharField(max_length=120, required=False)
    name_en = serializers.CharField(max_length=120, required=False, allow_blank=True)
    address = serializers.CharField(max_length=200, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if not {"name_ar", "name_en", "address", "phone", "is_active"} & set(attrs):
            raise serializers.ValidationError("Nothing to change.")
        return attrs


class RoleCreateSerializer(StrictSerializer):
    """A role the owner invents: a code, two names and what it holds."""

    code = serializers.SlugField(max_length=32)
    name_ar = serializers.CharField(max_length=60)
    name_en = serializers.CharField(max_length=60)
    permissions = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False, default=list
    )
    all_branches = serializers.BooleanField(required=False, default=False)


class RoleUpdateSerializer(StrictSerializer):
    name_ar = serializers.CharField(max_length=60, required=False)
    name_en = serializers.CharField(max_length=60, required=False)
    permissions = serializers.ListField(child=serializers.CharField(max_length=64), required=False)
    all_branches = serializers.BooleanField(required=False)


class OverrideSerializer(StrictSerializer):
    codename = serializers.CharField(max_length=64)
    effect = serializers.ChoiceField(choices=UserPermission.Effect.choices)


class StaffCreateSerializer(serializers.Serializer):
    """A new person. The password is temporary and must be replaced at the first sign-in."""

    employee_id = serializers.CharField(max_length=32)
    # The sign-in name. Left out, the person signs in with their employee id.
    username = serializers.CharField(max_length=64, required=False, allow_blank=True)
    full_name = serializers.CharField(max_length=160)
    email = serializers.EmailField(required=False, allow_blank=True)
    role_id = serializers.IntegerField()
    branch_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True
    )
    grade = serializers.CharField(required=False, allow_blank=True, max_length=32)
    password = serializers.CharField(write_only=True, max_length=128)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=128)


class StaffUpdateSerializer(StrictSerializer):
    """One person's role and the branches they work in."""

    role = serializers.IntegerField(required=False)
    branches = serializers.ListField(child=serializers.IntegerField(), required=False)
    grade = serializers.CharField(max_length=20, required=False, allow_blank=True)
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if not {"role", "branches", "grade"} & set(attrs):
            raise serializers.ValidationError("Nothing to change.")
        return attrs


class StaffPermissionSerializer(StrictSerializer):
    """The whole override set for one person: what is not listed is not overridden."""

    overrides = OverrideSerializer(many=True)
