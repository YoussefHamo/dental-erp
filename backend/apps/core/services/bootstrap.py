"""Idempotent first-run data: the center, six branches, roles and their permissions."""

from __future__ import annotations

from django.db import transaction

from apps.core.models import Branch, Center, Role, RolePermission
from apps.core.permissions_registry import ALL_BRANCH_ROLES, ROLE_LABELS, ROLE_MATRIX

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


@transaction.atomic
def sync_roles() -> None:
    """Make the DB match ROLE_MATRIX. Adds missing roles and permissions; never removes a
    permission an owner granted later, because roles are editable (spec 03-roles)."""
    for code, codenames in ROLE_MATRIX.items():
        name_ar, name_en = ROLE_LABELS[code]
        role, _ = Role.all_objects.get_or_create(
            code=code,
            defaults={
                "name_ar": name_ar,
                "name_en": name_en,
                "all_branches": code in ALL_BRANCH_ROLES,
            },
        )
        for codename in codenames:
            RolePermission.objects.get_or_create(role=role, codename=codename)
