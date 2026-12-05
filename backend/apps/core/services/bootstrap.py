"""Idempotent first-run data: the center, six branches, roles and their permissions."""

from __future__ import annotations

from django.db import transaction

from apps.core import permissions_registry as registry
from apps.core.models import Branch, Center, Role, RolePermission, SeededPermission

CENTER_NAME_AR = "الجوهرة لطب الأسنان"
CENTER_NAME_EN = "Aljawhara Dental Center"

# Codes are fixed by the spec decision log (3 Dec 2026): Agami is AG, not EG.
BRANCHES = [
    ("MI", "ميامي", "Miami"),
    ("SM", "سموحة", "Smouha"),
    ("NS", "نادي سموحة", "Nadi Smouha"),
    ("WD", "الورديان", "Wardian"),
    ("AG", "العجمي", "Agami"),
    ("HV", "هانوفيل", "Hanoville"),
]


@transaction.atomic
def ensure_center_and_branches() -> Center:
    center = Center.objects.order_by("id").first()  # live only; a soft-deleted one is history
    if center is None:
        center = Center.objects.create(name_ar=CENTER_NAME_AR, name_en=CENTER_NAME_EN)
    for code, name_ar, name_en in BRANCHES:
        Branch.all_objects.get_or_create(
            code=code, defaults={"center": center, "name_ar": name_ar, "name_en": name_en}
        )
    return center


# The grades billing's data migration seeds. A database that has had its tables truncated - which
# is what a transactional test does - keeps its schema but loses those rows, so anything that needs
# a grade has to be able to put them back instead of assuming the migration's work survives.
DOCTOR_GRADES = [("specialist", "أخصائي"), ("consultant", "استشاري")]


@transaction.atomic
def sync_doctor_grades() -> None:
    from apps.billing.models import DoctorGrade

    for sort, (code, name_ar) in enumerate(DOCTOR_GRADES):
        DoctorGrade.all_objects.get_or_create(
            code=code, defaults={"name_ar": name_ar, "sort": sort}
        )


@transaction.atomic
def sync_roles() -> None:
    """Seed the eight system roles from ROLE_MATRIX.

    The owner always holds every permission, so a release that adds one never locks the owner out.
    For the other roles a codename is granted the first time this system sees it and never again:
    after that the role belongs to the owner (spec 03-roles), so a permission they removed stays
    removed while a permission new to the release still lands."""
    for code, codenames in registry.ROLE_MATRIX.items():
        name_ar, name_en = registry.ROLE_LABELS[code]
        role, created = Role.all_objects.get_or_create(
            code=code,
            defaults={
                "name_ar": name_ar,
                "name_en": name_en,
                "all_branches": code in registry.ALL_BRANCH_ROLES,
                "is_system": True,
            },
        )
        if code == registry.RoleCode.OWNER.value:
            for codename in registry.ALL_PERMISSIONS:
                RolePermission.objects.get_or_create(role=role, codename=codename)
            continue
        for codename in codenames:
            if not created and SeededPermission.objects.filter(codename=codename).exists():
                continue
            RolePermission.objects.get_or_create(role=role, codename=codename)
    for codename in registry.ALL_PERMISSIONS:
        SeededPermission.objects.get_or_create(codename=codename)
