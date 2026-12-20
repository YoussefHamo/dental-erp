"""Idempotent bootstrap for the single center and its 6 fixed branches."""

from __future__ import annotations

from django.db import transaction

from apps.core.models import Branch, Center

CENTER_NAME = "مركز الجوهرة لطب الأسنان"

BRANCH_SEEDS: tuple[tuple[str, str, str], ...] = (
    ("MI", "ميامي", "Miami"),
    ("SM", "سموحة", "Smouha"),
    ("NS", "نادي سموحة", "Smouha Club"),
    ("WD", "الورديان", "El-Wardiyan"),
    ("AG", "العجمي", "Agami"),
    ("HV", "هانوفيل", "Hanoville"),
)


@transaction.atomic
def ensure_center_and_branches() -> tuple[Center, list[Branch]]:
    center = Center.objects.first()
    if center is None:
        center = Center.objects.create(name=CENTER_NAME)

    branches: list[Branch] = []
    for code, name_ar, name_en in BRANCH_SEEDS:
        branch, _ = Branch.objects.get_or_create(
            code=code,
            defaults={"center": center, "name_ar": name_ar, "name_en": name_en, "is_active": True},
        )
        branches.append(branch)
    return center, branches
