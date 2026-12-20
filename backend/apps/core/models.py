"""Core models: soft-delete base, center, 6 branches, users, and append-only audit log."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .permissions_registry import ROLE_PERMISSIONS


class SoftDeleteQuerySet(models.QuerySet):
    def delete(self):  # type: ignore[override]
        raise RuntimeError("Hard delete is disabled; use a service to soft-delete records.")


class SoftDeleteManager(models.Manager):
    def get_queryset(self) -> SoftDeleteQuerySet:
        return SoftDeleteQuerySet(self.model, using=self._db).filter(is_deleted=False)


class BaseModel(models.Model):
    """Audit timestamps/actors + soft-delete flags for every business model."""

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    all_objects = models.Manager()
    objects = SoftDeleteManager()

    class Meta:
        abstract = True
        default_manager_name = "objects"

    def delete(self, using=None, keep_parents=False):  # type: ignore[override]
        raise RuntimeError("Hard delete is disabled; use a service to soft-delete records.")

    def soft_delete(self, *, by) -> None:
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = by
        self.updated_by = by
        self.save(
            update_fields=["is_deleted", "deleted_at", "deleted_by", "updated_by", "updated_at"]
        )


class Center(BaseModel):
    name = models.CharField(max_length=200)

    def __str__(self) -> str:
        return self.name


class Branch(BaseModel):
    center = models.ForeignKey(Center, on_delete=models.PROTECT, related_name="branches")
    code = models.CharField(max_length=8)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["code"],
                condition=Q(is_deleted=False),
                name="uniq_active_branch_code",
            )
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name_ar}"


class RoleCode(models.TextChoices):
    OWNER = "owner", "المالك"
    BRANCH_MANAGER = "branch_manager", "مدير الفرع"
    DOCTOR = "doctor", "طبيب"
    RECEPTION = "reception", "استقبال"


class UserManager(BaseUserManager):
    def create_user(
        self,
        employee_id: str,
        password: str | None = None,
        *,
        full_name: str,
        role: str = RoleCode.RECEPTION,
        username: str = "",
        **extra,
    ):
        if not employee_id:
            raise ValueError("employee_id is required")
        user = self.model(
            employee_id=employee_id.strip().upper(),
            username=username.strip(),
            full_name=full_name.strip(),
            role=role,
            **extra,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    employee_id = models.CharField(max_length=40, unique=True)
    username = models.CharField(max_length=100, blank=True, db_index=True)
    full_name = models.CharField(max_length=150)
    role = models.CharField(max_length=32, choices=RoleCode.choices, default=RoleCode.RECEPTION)
    branches = models.ManyToManyField(Branch, blank=True, related_name="users")
    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "employee_id"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["employee_id"]

    @property
    def is_owner(self) -> bool:
        return self.role == RoleCode.OWNER

    def permission_codes(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, frozenset())

    def has_perm_code(self, code: str) -> bool:
        return self.is_active and code in self.permission_codes()

    def allowed_branch_ids(self) -> set[int]:
        if self.is_owner:
            return set(Branch.objects.filter(is_active=True).values_list("id", flat=True))
        return set(
            self.branches.filter(is_active=True, is_deleted=False).values_list("id", flat=True)
        )

    def __str__(self) -> str:
        return f"{self.employee_id} - {self.full_name}"


class AuditAction(models.TextChoices):
    CREATE = "create", "إنشاء"
    UPDATE = "update", "تعديل"
    DELETE = "delete", "حذف"
    STATUS_CHANGE = "status_change", "تغيير حالة"
    LOGIN_SUCCESS = "login_success", "دخول ناجح"
    LOGIN_FAILURE = "login_failure", "محاولة دخول فاشلة"
    LOGOUT = "logout", "تسجيل خروج"


class AuditLog(models.Model):
    """Append-only audit trail for sensitive actions and mutations."""

    id = models.BigAutoField(primary_key=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    branch = models.ForeignKey(
        Branch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    action = models.CharField(max_length=32, choices=AuditAction.choices, db_index=True)
    resource_type = models.CharField(max_length=64, db_index=True)
    resource_id = models.CharField(max_length=64, blank=True, db_index=True)
    summary = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    trace_id = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp", "-id"]

    def __str__(self) -> str:
        return f"{self.action}:{self.resource_type}:{self.resource_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("AuditLog is append-only and cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):  # type: ignore[override]
        raise RuntimeError("AuditLog is append-only and cannot be deleted.")
