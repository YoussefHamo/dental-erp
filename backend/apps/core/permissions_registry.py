"""The role set and permission matrix as code (SECURITY.md s4).

Roles come from docs/spec/03-roles.md. Adding or renaming a role or permission is a
spec-referenced change and must update ROLE_MATRIX; the role matrix test fails until it does.
Kept free of Django imports so models can import it.
"""

from __future__ import annotations

from django.db.models import TextChoices


class RoleCode(TextChoices):
    OWNER = "owner"
    BRANCH_MANAGER = "branch_manager"
    DOCTOR = "doctor"
    RECEPTION = "reception"
    ACCOUNTANT = "accountant"
    WAREHOUSE = "warehouse"
    HR = "hr"
    INSURANCE_AUDITOR = "insurance_auditor"


class P:
    """Permission codenames: <module>.<action>."""

    BRANCHES_READ = "branches.read"
    BRANCHES_MANAGE = "branches.manage"
    AUDIT_READ = "audit.read"
    ROLES_MANAGE = "roles.manage"
    PATIENTS_READ = "patients.read"
    PATIENTS_WRITE = "patients.write"
    PATIENTS_DELETE = "patients.delete"
    PATIENTS_MEDICAL = "patients.medical"
    APPOINTMENTS_READ = "appointments.read"
    APPOINTMENTS_WRITE = "appointments.write"  # book, move, cancel, waitlist
    APPOINTMENTS_COMPLETE = "appointments.complete"  # in chair / done: the clinician's call


ALL_PERMISSIONS = frozenset(
    value for name, value in vars(P).items() if not name.startswith("_") and isinstance(value, str)
)

ROLE_LABELS: dict[str, tuple[str, str]] = {
    RoleCode.OWNER: ("مالك", "Owner"),
    RoleCode.BRANCH_MANAGER: ("مدير فرع", "Branch manager"),
    RoleCode.DOCTOR: ("دكتور", "Doctor"),
    RoleCode.RECEPTION: ("استقبال", "Reception"),
    RoleCode.ACCOUNTANT: ("محاسب", "Accountant"),
    RoleCode.WAREHOUSE: ("مخزن", "Warehouse"),
    RoleCode.HR: ("HR", "HR"),
    RoleCode.INSURANCE_AUDITOR: ("مراجع شركات", "Insurance auditor"),
}

# Only the owner sees every branch (spec 03-roles: "المالك يشوف كل الفروع").
ALL_BRANCH_ROLES = frozenset({RoleCode.OWNER})

ROLE_MATRIX: dict[str, frozenset[str]] = {
    RoleCode.OWNER: ALL_PERMISSIONS,
    RoleCode.BRANCH_MANAGER: frozenset(
        {
            P.BRANCHES_READ,
            P.AUDIT_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.PATIENTS_DELETE,
            P.PATIENTS_MEDICAL,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_WRITE,
            P.APPOINTMENTS_COMPLETE,
        }
    ),
    RoleCode.DOCTOR: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.PATIENTS_MEDICAL,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_COMPLETE,
        }
    ),
    RoleCode.RECEPTION: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_WRITE,
        }
    ),
    RoleCode.ACCOUNTANT: frozenset({P.BRANCHES_READ, P.PATIENTS_READ}),
    RoleCode.WAREHOUSE: frozenset({P.BRANCHES_READ}),
    RoleCode.HR: frozenset({P.BRANCHES_READ}),
    RoleCode.INSURANCE_AUDITOR: frozenset({P.BRANCHES_READ}),
}
