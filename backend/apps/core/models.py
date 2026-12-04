"""Core models: tenancy (Center > Branch), roles, users, audit log.

BaseModel carries soft delete and audit fields for every business model
(BACKEND_STANDARDS.md s2, s7). Hard delete is not available through the ORM API.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.permissions_registry import RoleCode


class SoftDeleteQuerySet(models.QuerySet):
    def delete(self):  # type: ignore[override]
        raise NotImplementedError("Hard delete is disabled. Use a service that soft-deletes.")


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):  # type: ignore[misc]
    def get_queryset(self) -> SoftDeleteQuerySet:
        return super().get_queryset().filter(is_deleted=False)


class AllObjectsManager(models.Manager.from_queryset(SoftDeleteQuerySet)):  # type: ignore[misc]
    """Includes soft-deleted rows. For services and migrations only, never for list endpoints."""


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        abstract = True
        base_manager_name = "all_objects"

    def delete(self, *args, **kwargs):  # type: ignore[override]
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at", "updated_at"])


class Center(BaseModel):
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True, default="")

    def __str__(self) -> str:
        return self.name_en or self.name_ar


class Branch(BaseModel):
    center = models.ForeignKey(Center, on_delete=models.PROTECT, related_name="branches")
    code = models.CharField(max_length=2)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["code"], name="uniq_branch_code")]
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class BranchScopedModel(BaseModel):
    """Base for every business record that belongs to one branch (ARCHITECTURE.md s2.3).

    Query it only through `core.selectors.for_user(qs, user)`.
    """

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, db_index=True, related_name="+")

    class Meta:
        abstract = True


class Role(BaseModel):
    code = models.CharField(max_length=32, choices=RoleCode.choices)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    # Owner sees every branch; everyone else sees only the branches assigned to them.
    all_branches = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["code"], name="uniq_role_code")]
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    codename = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "codename"], name="uniq_role_permission")
        ]

    def __str__(self) -> str:
        return f"{self.role_id}:{self.codename}"


class UserManager(BaseUserManager["User"]):
    def create_user(self, employee_id: str, password: str, **extra) -> User:
        if not employee_id or not password:
            raise ValueError("employee_id and password are required")
        user = self.model(employee_id=employee_id.strip().upper(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    """Staff account. Deactivation (`is_active=False`) is the soft delete for people.

    No MFA fields yet; the slot stays free so adding MFA needs no migration of this table
    (SECURITY.md s2).
    """

    employee_id = models.CharField(max_length=32, unique=True)
    email = models.EmailField(blank=True, default="")
    full_name = models.CharField(max_length=120)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="users")
    branches = models.ManyToManyField(Branch, blank=True, related_name="staff")
    is_active = models.BooleanField(default=True)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "employee_id"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="uniq_user_email_ci",
            )
        ]

    def __str__(self) -> str:
        return self.employee_id

    def is_locked(self) -> bool:
        return self.locked_until is not None and self.locked_until > timezone.now()

    def permission_codes(self) -> frozenset[str]:
        cached = getattr(self, "_permission_codes", None)
        if cached is None:
            cached = frozenset(self.role.permissions.values_list("codename", flat=True))
            self._permission_codes = cached
        return cached

    def has_permission_code(self, codename: str) -> bool:
        return self.is_active and codename in self.permission_codes()


class AuditAction(models.TextChoices):
    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILURE = "login_failure"
    LOGIN_LOCKOUT = "login_lockout"
    LOGOUT = "logout"
    TOKEN_ISSUED = "token_issued"  # noqa: S105 - an audit action name, not a credential
    PERMISSION_DENIED = "permission_denied"
    CREATE = "create"
    UPDATE = "update"
    SOFT_DELETE = "soft_delete"


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):  # type: ignore[override]
        raise NotImplementedError("Audit rows are append-only.")

    def delete(self):  # type: ignore[override]
        raise NotImplementedError("Audit rows are append-only.")

    def bulk_update(self, *args, **kwargs):  # type: ignore[override]
        raise NotImplementedError("Audit rows are append-only.")


class AuditLog(models.Model):
    """Who did what, to which object, with the before and after (SECURITY.md s8).

    Append-only: no update or delete path exists in the codebase. The production DB role
    must also lack UPDATE/DELETE on this table (deploy-time task, see docs/SECURITY.md).
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    role_at_time = models.CharField(max_length=32, blank=True, default="")
    branch = models.ForeignKey(
        Branch, null=True, blank=True, on_delete=models.PROTECT, db_index=True, related_name="+"
    )
    action = models.CharField(max_length=32, choices=AuditAction.choices, db_index=True)
    object_type = models.CharField(max_length=64, blank=True, default="")
    object_id = models.CharField(max_length=64, blank=True, default="")
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    reason = models.CharField(max_length=500, blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self) -> str:
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.action} {self.object_type}:{self.object_id}"

    def save(self, *args, **kwargs):  # type: ignore[override]
        if self.pk is not None:
            raise PermissionError("Audit rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):  # type: ignore[override]
        raise PermissionError("Audit rows are append-only.")
