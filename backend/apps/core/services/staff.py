"""Per-person permission overrides the owner sets from Settings (spec 03-roles).

A role is the normal way to hold permissions; an override is the exception for one person - one
extra action they need, or one the role gives them that they should not have. A deny wins.
"""

from __future__ import annotations

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, Branch, Role, User, UserPermission
from apps.core.permissions_registry import ALL_PERMISSIONS, P, RoleCode
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit

OWNER = RoleCode.OWNER.value


def _sees_everyone(user: User) -> bool:
    """roles.manage is a whole-centre power, so whoever holds it reads every person; staff.manage
    is a branch power and reads that branch."""
    return user.role.all_branches or user.has_permission_code(P.ROLES_MANAGE)


def _visible_to(user: User) -> QuerySet:
    """The people this person may manage: their own branches, or everyone for an all-branch role.

    staff.manage is a branch power for a manager and HR, so the list is a branch list. A person
    with no branch rows of their own still sees their own row, never everyone's.
    """
    qs = User.objects.select_related("role").prefetch_related("branches", "permission_overrides")
    if _sees_everyone(user):
        return qs
    mine = allowed_branch_ids(user)
    return qs.filter(Q(branches__in=mine) | Q(pk=user.pk)).distinct()


def staff_list(user: User):
    """Everyone active this person may manage, with their role, branches and overrides."""
    return _visible_to(user).filter(is_active=True).order_by("employee_id")


def staff_by_id(user: User, pk: int) -> User | None:
    """One person, or None when they are outside this person's branches (a 404, never a 403)."""
    return _visible_to(user).filter(pk=pk).first()


def _checked(overrides) -> dict[str, str]:
    wanted: dict[str, str] = {}
    for row in overrides:
        codename = row["codename"]
        if codename not in ALL_PERMISSIONS:
            raise ValidationFailed(
                "Unknown permission.",
                field_errors={"overrides": [f"Unknown: {codename}"]},
                code="unknown_permission",
            )
        if codename == P.ROLES_MANAGE:
            raise ValidationFailed(
                "Only the owner manages roles and permissions.",
                field_errors={"overrides": ["Reserved for the owner."]},
                code="roles_manage_owner_only",
            )
        if codename in wanted:
            raise ValidationFailed(
                "A permission is set once.",
                field_errors={"overrides": [f"Twice: {codename}"]},
                code="duplicate_override",
            )
        wanted[codename] = row["effect"]
    return wanted


@transaction.atomic
def set_overrides(*, user: User, staff_id: int, overrides, ip: str | None = None) -> User:
    """Replace one person's overrides. The owner does this, and never for themselves."""
    staff = User.objects.select_for_update().select_related("role").filter(pk=staff_id).first()
    if staff is None:
        raise NotFoundInBranch("Not found.")
    if staff.pk == user.pk:
        raise InvariantViolation("You cannot change your own permissions.", code="own_permissions")
    if staff.role.code == OWNER:
        raise InvariantViolation(
            "The owner already holds every permission.", code="owner_permissions"
        )
    if not staff.is_active:
        raise InvariantViolation("This person is deactivated.", code="inactive_staff")
    wanted = _checked(overrides)
    before = dict(staff.permission_overrides.values_list("codename", "effect"))
    if before == wanted:
        return staff
    staff.permission_overrides.all().delete()
    for codename, effect in sorted(wanted.items()):
        UserPermission.objects.create(user=staff, codename=codename, effect=effect)
    record_audit(
        action="staff.permissions_update",
        actor=user,
        object_type="core.User",
        object_id=staff.pk,
        before={"overrides": before},
        after={"overrides": wanted},
        ip=ip,
    )
    return staff


def _refuse_unreachable(*, user: User, staff: User) -> None:
    """A manager or HR may only touch a person who works in one of their own branches."""
    if _sees_everyone(user):
        return
    mine = allowed_branch_ids(user)
    if not set(staff.branches.values_list("pk", flat=True)) & mine:
        raise NotFoundInBranch("Not found.")


def _refuse_foreign_branches(*, user: User, branch_ids: list[int]) -> None:
    """A manager or HR reaches only their own branches, so they may place nobody outside them.

    A 404, not a 403: the branch is not theirs to know about (SECURITY.md s4).
    """
    outside = set(branch_ids) - allowed_branch_ids(user)
    if outside:
        raise NotFoundInBranch("Not found.")


def _refuse_orphaning(*, staff: User, role: Role, lost_branch_ids: list[int]) -> None:
    """Refuse a change that would leave work nobody can finish (spec 03-roles, slice 2).

    Each refusal names the person and what to do first, because the settings screen shows the
    message as it is and a dead end there costs a branch its day.
    """
    from apps.appointments.models import Appointment, DoctorHours, Status
    from apps.billing.models import Shift

    live = (Status.BOOKED, Status.CONFIRMED, Status.ARRIVED, Status.PROGRESS, Status.POSTPONED)
    open_shift = Shift.objects.filter(user=staff, closed_at__isnull=True, is_deleted=False).first()
    if open_shift is not None and role.pk != staff.role_id:
        raise InvariantViolation(
            f"{staff.full_name} has an open shift in {open_shift.branch.code}. Close it first.",
            code="open_shift_blocks_role",
            details={"branch": open_shift.branch_id, "shift": open_shift.pk},
        )
    for branch_id in lost_branch_ids:
        shift = Shift.objects.filter(
            user=staff, branch_id=branch_id, closed_at__isnull=True, is_deleted=False
        ).first()
        if shift is not None:
            raise InvariantViolation(
                f"{staff.full_name} has an open shift there. Close it first.",
                code="open_shift_in_branch",
                details={"branch": branch_id, "shift": shift.pk},
            )
        soon = Appointment.objects.filter(
            doctor=staff,
            branch_id=branch_id,
            status__in=live,
            start__gte=timezone.now(),
        ).count()
        if soon:
            raise InvariantViolation(
                f"{staff.full_name} has {soon} appointment(s) ahead there. Move them first.",
                code="future_appointments_in_branch",
                details={"branch": branch_id, "count": soon},
            )
        for hours in DoctorHours.objects.filter(
            doctor=staff, branch_id=branch_id, is_deleted=False
        ).select_related("clinic"):
            if hours.clinic_id is None and hours.clinic_number is None:
                continue
            # The clinic is a row, and two clinics can share a number: "عيادة 1 بيدو" is not
            # "عيادة 1 كبار". Grouping by the number would read a colleague in the other clinic as
            # cover and let the last doctor of this one go, so the row is what counts. A day saved
            # before clinics were rows falls back to its number, and only a row that is also
            # number-only counts as cover for it.
            others = DoctorHours.objects.filter(
                branch_id=branch_id, weekday=hours.weekday, is_deleted=False
            ).exclude(doctor=staff)
            if hours.clinic_id is not None:
                others = others.filter(clinic_id=hours.clinic_id)
                label = hours.clinic.name_ar
            else:
                others = others.filter(clinic_id__isnull=True, clinic_number=hours.clinic_number)
                label = f"clinic {hours.clinic_number}"
            if not others.exists():
                raise InvariantViolation(
                    f"{staff.full_name} is the only doctor in {label} on that day. "
                    "Assign another doctor first.",
                    code="sole_clinic_doctor_in_branch",
                    details={
                        "branch": branch_id,
                        "weekday": hours.weekday,
                        "clinic": hours.clinic_id,
                    },
                )


def _valid_password(raw: str, staff: User | None = None) -> str:
    try:
        password_validation.validate_password(raw, staff)
    except DjangoValidationError as exc:
        raise ValidationFailed(
            "That password is too weak.",
            code="weak_password",
            field_errors={"password": list(exc.messages)},
        ) from exc
    return raw


@transaction.atomic
def create_staff(
    *,
    user: User,
    employee_id: str,
    full_name: str,
    role_id: int,
    branch_ids: list[int],
    password: str,
    email: str = "",
    grade_code: str = "",
    username: str = "",
    ip: str | None = None,
) -> User:
    """Add one person (spec 05: الموظفين). The password is temporary: the first sign-in must
    replace it, because the person who typed it was not the person it belongs to."""
    from apps.billing.models import DoctorBilling, DoctorGrade

    code = (employee_id or "").strip()
    name = (full_name or "").strip()
    if not code or not name:
        raise ValidationFailed(
            "An employee needs an id and a name.",
            code="employee_incomplete",
            field_errors={"employee_id": ["required"], "full_name": ["required"]},
        )
    # An identifier has to name one person. An employee id that is somebody's username, or a
    # username that is somebody's employee id, would make signing in with it ambiguous.
    if User.objects.filter(
        Q(employee_id__iexact=code) | Q(username__iexact=code) | Q(email__iexact=code)
    ).exists():
        raise ValidationFailed(
            "That employee id is taken.",
            code="employee_id_taken",
            field_errors={"employee_id": ["taken"]},
        )
    sign_in = (username or "").strip() or code
    if User.objects.filter(
        Q(username__iexact=sign_in) | Q(employee_id__iexact=sign_in) | Q(email__iexact=sign_in)
    ).exists():
        raise ValidationFailed(
            "That username is taken.",
            code="username_taken",
            field_errors={"username": ["taken"]},
        )
    mail = (email or "").strip()
    if (
        mail
        and User.objects.filter(
            Q(email__iexact=mail) | Q(username__iexact=mail) | Q(employee_id__iexact=mail)
        ).exists()
    ):
        raise ValidationFailed(
            "That email is on another account.",
            code="email_taken",
            field_errors={"email": ["taken"]},
        )
    role = Role.objects.filter(pk=role_id, is_deleted=False).first()
    if role is None:
        raise ValidationFailed(
            "Unknown role.", code="unknown_role", field_errors={"role": ["unknown"]}
        )
    if role.code == OWNER:
        raise InvariantViolation("There is one owner.", code="owner_role")
    branches: list[Branch] = []
    if not role.all_branches:
        wanted = list(dict.fromkeys(branch_ids or []))
        found = {
            b.pk: b for b in Branch.objects.filter(pk__in=wanted, is_deleted=False, is_active=True)
        }
        if len(found) != len(wanted):
            raise ValidationFailed(
                "Unknown or closed branch.",
                code="unknown_branch",
                field_errors={"branches": ["unknown"]},
            )
        if not found:
            raise ValidationFailed(
                "This role works in named branches. Pick at least one.",
                code="branches_required",
                field_errors={"branches": ["required"]},
            )
        _refuse_foreign_branches(user=user, branch_ids=list(found))
        branches = list(found.values())
    grade = None
    if grade_code:
        grade = DoctorGrade.objects.filter(code=grade_code).first()
        if grade is None:
            raise ValidationFailed(
                "Unknown grade.", code="unknown_grade", field_errors={"grade": ["unknown"]}
            )
    _valid_password(password)
    person = User(
        employee_id=code,
        username=sign_in,
        full_name=name,
        email=mail,
        role=role,
        must_change_password=True,
    )
    person.set_password(password)
    person.save()
    if branches:
        person.branches.set(branches)
    if grade is not None:
        DoctorBilling.objects.create(doctor=person, grade=grade, created_by=user)
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        object_type="core.User",
        object_id=person.pk,
        after={
            "employee_id": code,
            "username": sign_in,
            "role": role.code,
            "branches": sorted(b.code for b in branches),
            "grade": grade.code if grade else "",
        },
        ip=ip,
    )
    return person


@transaction.atomic
def reset_password(*, user: User, staff_id: int, password: str, ip: str | None = None) -> User:
    """Hand someone a temporary password. They must replace it at the next sign-in."""
    staff = User.objects.select_for_update().select_related("role").filter(pk=staff_id).first()
    if staff is None:
        raise NotFoundInBranch("Not found.")
    if staff.pk == user.pk:
        raise InvariantViolation("Change your own password from your profile.", code="own_password")
    if staff.role.code == OWNER:
        raise InvariantViolation("The owner's password is the owner's own.", code="owner_password")
    mine = set(allowed_branch_ids(user))
    if not set(staff.branches.values_list("pk", flat=True)) & mine:
        raise NotFoundInBranch("Not found.")
    if not staff.is_active:
        raise InvariantViolation("This person is deactivated.", code="inactive_staff")
    _valid_password(password, staff)
    staff.set_password(password)
    staff.must_change_password = True
    staff.failed_login_count = 0
    staff.locked_until = None
    staff.save(
        update_fields=[
            "password",
            "must_change_password",
            "failed_login_count",
            "locked_until",
            # The stamp is what ends this person's open mobile sessions (services/tokens.py).
            "password_changed_at",
        ]
    )
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="core.User",
        object_id=staff.pk,
        after={"password_reset": True, "must_change_password": True},
        ip=ip,
    )
    return staff


@transaction.atomic
def change_own_password(
    *, user: User, current_password: str, new_password: str, ip: str | None = None
) -> User:
    """The person changes their own password. The current one has to be known first."""
    if not user.check_password(current_password):
        raise ValidationFailed(
            "That is not your current password.",
            code="wrong_password",
            field_errors={"current_password": ["wrong"]},
        )
    if current_password == new_password:
        raise ValidationFailed(
            "Pick a password you have not used here.",
            code="same_password",
            field_errors={"new_password": ["same"]},
        )
    _valid_password(new_password, user)
    user.set_password(new_password)
    user.must_change_password = False
    # `password_changed_at` is in update_fields so the mobile sessions opened with the old password
    # end here, not at some later full save (services/tokens.py reads the stamp off the token).
    user.save(update_fields=["password", "must_change_password", "password_changed_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        object_type="core.User",
        object_id=user.pk,
        after={"password_changed": True},
        ip=ip,
    )
    return user


def _assignment(user: User) -> dict:
    """What the audit compares: the role, the branches, and the person's own overrides."""
    from apps.billing.models import DoctorBilling

    billing = DoctorBilling.objects.filter(doctor=user).select_related("grade").first()
    return {
        "role": user.role.code,
        "branches": sorted(user.branches.values_list("code", flat=True)),
        "overrides": dict(user.permission_overrides.values_list("codename", "effect")),
        "grade": billing.grade.code if billing else "",
    }


@transaction.atomic
def assign(
    *, user: User, staff_id: int, changes: dict, ip: str | None = None, reason: str = ""
) -> User:
    """Give one person a role and the branches they work in. The owner does this (spec 03-roles).

    Refused: changing your own role, a second owner, touching the owner's row, and branches on a
    role that already sees every branch."""
    staff = User.objects.select_for_update().select_related("role").filter(pk=staff_id).first()
    if staff is None:
        raise NotFoundInBranch("Not found.")
    _refuse_unreachable(user=user, staff=staff)
    if staff.role.code == OWNER:
        raise InvariantViolation(
            "The owner keeps the owner role and every branch.", code="owner_staff"
        )
    if not staff.is_active:
        raise InvariantViolation("This person is deactivated.", code="inactive_staff")
    if {"branches", "grade"} & set(changes) and not user.has_permission_code(P.STAFF_MANAGE):
        # The other half of the split: whoever only manages roles does not place people.
        raise PermissionDeniedForRole(
            "Setting a branch or a grade is staff.manage.", code="staff_manage_required"
        )
    role = staff.role
    if "role" in changes:
        if not user.has_permission_code(P.ROLES_MANAGE):
            # Who holds which role is the roles half of the split: staff.manage gives a person
            # their branch and grade, not a new set of powers.
            raise PermissionDeniedForRole(
                "Changing someone's role is the owner's.", code="role_change_needs_roles_manage"
            )
        if staff.pk == user.pk:
            raise InvariantViolation("You cannot change your own role.", code="own_role")
        role = Role.objects.filter(pk=changes["role"], is_deleted=False).first()
        if role is None:
            raise ValidationFailed(
                "Unknown role.",
                code="unknown_role",
                field_errors={"role": ["Unknown role."]},
            )
        if role.code == OWNER:
            raise InvariantViolation("There is one owner.", code="owner_role")
    branches: list[Branch] | None = None
    if "branches" in changes:
        wanted = list(dict.fromkeys(changes["branches"]))
        found = {
            branch.pk: branch for branch in Branch.objects.filter(pk__in=wanted, is_deleted=False)
        }
        if len(found) != len(wanted):
            raise ValidationFailed(
                "Unknown branch.",
                code="unknown_branch",
                field_errors={"branches": ["Unknown branch."]},
            )
        inactive = sorted(b.code for b in found.values() if not b.is_active)
        if inactive:
            raise ValidationFailed(
                "That branch is closed.",
                code="inactive_branch",
                field_errors={"branches": [f"Closed: {code}" for code in inactive]},
            )
        _refuse_foreign_branches(user=user, branch_ids=wanted)
        if role.all_branches and wanted:
            raise ValidationFailed(
                "This role sees every branch already.",
                code="all_branches_role",
                field_errors={"branches": ["Not needed: the role sees every branch."]},
            )
        branches = list(found.values())
    role_changed = staff.role_id != role.pk
    lost: list[int] = []
    if branches is not None:
        current = set(staff.branches.values_list("pk", flat=True))
        lost = sorted(current - {b.pk for b in branches})
    grade = None
    if "grade" in changes:
        from apps.billing.models import DoctorGrade

        code = (changes["grade"] or "").strip()
        if code:
            grade = DoctorGrade.objects.filter(code=code).first()
            if grade is None:
                raise ValidationFailed(
                    "Unknown grade.", code="unknown_grade", field_errors={"grade": ["unknown"]}
                )
    if role_changed or lost:
        _refuse_orphaning(staff=staff, role=role, lost_branch_ids=lost)
    before = _assignment(staff)
    staff.role = role
    staff.save(update_fields=["role"])
    if role_changed:
        # A new role is a new start: the overrides were set against the old one.
        staff.permission_overrides.all().delete()
    if role.all_branches:
        # The role sees every branch, so the person's own branch rows would only mislead the screen.
        staff.branches.clear()
    elif branches is not None:
        staff.branches.set(branches)
    if "grade" in changes:
        from apps.billing.models import DoctorBilling

        row = DoctorBilling.objects.filter(doctor=staff).first()
        if grade is None:
            if row is not None:
                row.delete()
        elif row is None:
            DoctorBilling.objects.create(doctor=staff, grade=grade, created_by=user)
        else:
            row.grade = grade
            row.save(update_fields=["grade", "updated_at"])
    after = _assignment(staff)
    if before == after:
        return staff
    record_audit(
        action="staff.update",
        actor=user,
        object_type="core.User",
        object_id=staff.pk,
        before=before,
        after=after,
        reason=reason,
        ip=ip,
    )
    return staff
