"""Core models: tenancy (Center > Branch), roles, users, audit log.

BaseModel carries soft delete and audit fields for every business model
(BACKEND_STANDARDS.md s2, s7). Hard delete is not available through the ORM API.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q, Value
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.errors import InvariantViolation
from apps.core.permissions_registry import ALL_PERMISSIONS, RoleCode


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
        fields = ["is_deleted", "deleted_at", "updated_at"]
        # A caller that names who deleted the row means it (coverage rules, reviewer, 7 Dec): the
        # soft delete is the only write, so the name has to travel with it or it is lost.
        if self.deleted_by_id is not None:
            fields.append("deleted_by")
        self.save(update_fields=fields)


class Center(BaseModel):
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        constraints = [
            # At most one live Center per deployment (ARCHITECTURE.md s10). The constant
            # expression makes every live row collide; soft-deleted rows are exempt.
            models.UniqueConstraint(
                Value(1), condition=Q(is_deleted=False), name="one_live_center"
            ),
        ]

    def __str__(self) -> str:
        return self.name_en or self.name_ar


class Branch(BaseModel):
    center = models.ForeignKey(Center, on_delete=models.PROTECT, related_name="branches")
    code = models.CharField(max_length=2)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True, default="")
    # How the branch is reached, shown on the branches screen and printed on documents later.
    # Working hours are NOT here: spec 05 keeps them in the appointments settings.
    address = models.CharField(max_length=200, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["code"], name="uniq_branch_code")]
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class InactiveBranchError(InvariantViolation):
    """Raised when a new record would be created in a deactivated branch."""

    default_code = "branch_inactive"


def _refuse_inactive(branch_ids) -> None:
    closed = Q(is_active=False) | Q(is_deleted=True)  # a soft-deleted branch is closed too
    if Branch.all_objects.filter(closed, pk__in=set(branch_ids)).exists():
        raise InactiveBranchError("New records cannot be created in an inactive branch.")


class BranchScopedManager(SoftDeleteManager):
    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        _refuse_inactive(o.branch_id for o in objs)
        return super().bulk_create(objs, *args, **kwargs)


class BranchScopedModel(BaseModel):
    """Base for every business record that belongs to one branch (ARCHITECTURE.md s2.3).

    Query it only through `core.selectors.for_user(qs, user)`. Creating a row in an inactive
    branch is refused here, for every subclass (`save`, `objects.create`, `bulk_create`).
    Existing rows stay editable so history can be closed out. Do not override `save` or `objects`
    in a subclass without calling this; a guard test checks that.
    """

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, db_index=True, related_name="+")

    objects = BranchScopedManager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):  # type: ignore[override]
        if self._state.adding:
            _refuse_inactive([self.branch_id])
        super().save(*args, **kwargs)


class Role(BaseModel):
    # Free-form: the owner may add roles beyond the eight in spec 03-roles. The system ones are
    # seeded from ROLE_MATRIX, carry is_system and cannot be deleted.
    code = models.SlugField(max_length=32)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    # Owner sees every branch; everyone else sees only the branches assigned to them.
    all_branches = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False)

    class Meta:
        constraints = [
            # Live only: the code of a role the owner deleted is free again.
            models.UniqueConstraint(
                fields=["code"], condition=models.Q(is_deleted=False), name="uniq_live_role_code"
            )
        ]
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class SeededPermission(models.Model):
    """A permission codename the seeder has already handed to the roles that hold it by default.

    Without it seeding cannot tell a permission new to the release from one the owner took away,
    and would either miss the new one or undo the removal (spec 03-roles)."""

    codename = models.CharField(max_length=64, unique=True)

    def __str__(self) -> str:
        return self.codename


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    codename = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "codename"], name="uniq_role_permission")
        ]

    def __str__(self) -> str:
        return f"{self.role_id}:{self.codename}"


class UserPermission(models.Model):
    """One permission given to or taken from one person, on top of their role (spec 03-roles).

    A deny wins over a grant. Overrides exist so one person can be trusted with one extra action,
    or held back from one, without inventing a role for it."""

    class Effect(models.TextChoices):
        GRANT = "grant", "منح"
        DENY = "deny", "سحب"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="permission_overrides"
    )
    codename = models.CharField(max_length=64)
    effect = models.CharField(max_length=5, choices=Effect.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "codename"], name="uniq_user_permission_override"
            )
        ]
        ordering = ["codename"]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.codename}:{self.effect}"


class UserManager(BaseUserManager["User"]):
    def create_user(self, employee_id: str, password: str, **extra) -> User:
        if not employee_id or not password:
            raise ValueError("employee_id and password are required")
        code = employee_id.strip().upper()
        # Every account has a sign-in name; an account made without one signs in by its id.
        extra["username"] = (extra.get("username") or code).strip()
        user = self.model(employee_id=code, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    """Staff account. Deactivation (`is_active=False`) is the soft delete for people.

    No MFA fields yet; the slot stays free so adding MFA needs no migration of this table
    (SECURITY.md s2).
    """

    employee_id = models.CharField(max_length=32, unique=True)
    # The sign-in name, stored exactly as typed: it holds Arabic and spaces ("يوسف خليل"), so it
    # is never lowercased, transliterated or trimmed beyond its edges. Matching is case-insensitive
    # only. An account that never set one signs in with its employee id, which is what create_staff
    # and the manager fill in.
    username = models.CharField(max_length=64)
    email = models.EmailField(blank=True, default="")
    full_name = models.CharField(max_length=120)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="users")
    branches = models.ManyToManyField(Branch, blank=True, related_name="staff")
    is_active = models.BooleanField(default=True)
    # Set when an owner or manager hands someone a temporary password: the first sign-in must
    # replace it before anything else happens (spec 03-roles, SECURITY.md).
    must_change_password = models.BooleanField(default=False)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    # When the password last changed. A mobile refresh token carries this instant, so replacing a
    # password ends every session that was opened with the old one (SECURITY.md s2). A browser
    # session already dies on the change through Django's own session hash; this is the same rule
    # for the bearer tokens, which have no session to compare.
    password_changed_at = models.DateTimeField(default=timezone.now)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "employee_id"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("username"), name="uniq_user_username_ci"),
            models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="uniq_user_email_ci",
            ),
        ]

    def __str__(self) -> str:
        return self.employee_id

    def is_locked(self) -> bool:
        return self.locked_until is not None and self.locked_until > timezone.now()

    def set_password(self, raw_password: str) -> None:
        """Hash a new password and stamp the change, so tokens issued with the old one stop.

        The stamp lives here rather than in each caller: a password is replaced from the staff
        screen, the profile screen, the owner bootstrap and the demo seed, and every one of them
        must end the sessions that the old password opened.
        """
        super().set_password(raw_password)
        self.password_changed_at = timezone.now()

    def permission_codes(self) -> frozenset[str]:
        """What this person may do: the role's permissions, with their own overrides applied.

        A deny takes one away, a grant adds one; a deny wins over a grant. The owner holds every
        permission whatever the rows say, so the system can never be locked out."""
        cached = getattr(self, "_permission_codes", None)
        if cached is None:
            if self.role.code == RoleCode.OWNER.value:
                self._permission_codes = ALL_PERMISSIONS
                return self._permission_codes
            held = set(self.role.permissions.values_list("codename", flat=True))
            overrides = dict(self.permission_overrides.values_list("codename", "effect"))
            held = {code for code in held if overrides.get(code) != "deny"}
            held |= {code for code, effect in overrides.items() if effect == "grant"}
            cached = frozenset(held)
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


class LoginFailureWindow(models.Model):
    """Failed-login counter per client address and fixed one-hour window (SECURITY.md s3).

    A row is the window: `window_start` plus `count`. Increments are single atomic UPDATEs, so
    concurrent workers never lose one, and the window cannot slide because the start time is
    written once. Not a BaseModel: it is operational state, not business data."""

    key = models.CharField(max_length=64, unique=True)
    window_start = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.key[:8]} x{self.count}"


class Notification(BaseModel):
    """An in-app notice to one person (spec 03: the alerts a role gets when something in its
    permissions happens). No SMS, no WhatsApp, no email. A person reads their own rows, like /me;
    there is no permission codename for it."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=30, db_index=True)
    title_ar = models.CharField(max_length=160)
    body_ar = models.CharField(max_length=500, blank=True, default="")
    object_type = models.CharField(max_length=60, blank=True, default="")
    object_id = models.CharField(max_length=40, blank=True, default="")
    branch = models.ForeignKey(
        Branch, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["user", "read_at"], name="notif_user_unread"),
            # The live signal's notification stamp: one person's newest notice, index alone.
            models.Index(
                fields=["user", "updated_at"],
                name="notif_user_updated",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.kind}"
