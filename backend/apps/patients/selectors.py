"""Patient reads. Branch scoping goes through `core.selectors.for_user` and nowhere else."""

from __future__ import annotations

import re

from django.db.models import Q, QuerySet

from apps.core.models import Branch, User
from apps.core.selectors import allowed_branch_ids, for_user
from apps.patients.models import Patient
from apps.patients.normalize import (
    InvalidPhone,
    ascii_digits,
    normalize_name,
    normalize_phone,
)

FILE_NUMBER = re.compile(r"^([A-Za-z]{2})[\s\-]*(\d{1,6})$")


def patients_for_user(user: User) -> QuerySet[Patient]:
    return for_user(Patient.objects.select_related("branch", "company"), user)


def _phone_fragment(digits: str) -> str:
    """Digits as they appear inside a canonical +20 number: drop a leading 0 or 20."""
    if digits.startswith("20") and len(digits) > 4:
        return digits[2:]
    return digits.lstrip("0") or digits


def _filter_for_query(q: str) -> Q | None:
    text = ascii_digits(q).strip()
    if not text:
        return None
    match = FILE_NUMBER.match(text)
    if match:
        number = f"{match.group(1).upper()}-{int(match.group(2)):06d}"
        return Q(file_number=number)
    compact = re.sub(r"[\s\-+]", "", text)
    if compact.isdigit():
        if len(compact) == 14:
            return Q(national_id=compact)
        sequence = Q(file_number__endswith=f"-{int(compact):06d}") if len(compact) <= 6 else Q()
        if len(compact) < 4 or (compact.startswith("00") and len(compact) <= 6):
            return sequence  # 3 or 000003: a file sequence number, too short to be a phone
        fragment = _phone_fragment(compact)
        cond = Q(phone__contains=fragment) | Q(phone2__contains=fragment)
        if len(compact) >= 6:
            cond |= Q(national_id__startswith=compact)
        return cond | sequence if sequence else cond
    cond = Q()
    for token in normalize_name(text).split():
        cond &= Q(name_search__contains=token)
    return cond


def search_patients(user: User, q: str) -> QuerySet[Patient]:
    """One query: the user's branches, narrowed by the text. An empty text lists everything."""
    qs = patients_for_user(user)
    cond = _filter_for_query(q) if q else None
    return qs.filter(cond) if cond is not None else qs


def exact_lookup_filter(q: str) -> Q | None:
    """The condition for an exact identifier (full file number, national ID, full phone). Only
    these may produce a 'found in another branch' hint: a name search must not let one branch
    fish for patients of another."""
    text = ascii_digits(q).strip()
    match = FILE_NUMBER.match(text)
    if match:
        return Q(file_number=f"{match.group(1).upper()}-{int(match.group(2)):06d}")
    compact = re.sub(r"[\s\-+]", "", text)
    if compact.isdigit() and len(compact) == 14:
        return Q(national_id=compact)
    try:
        phone = normalize_phone(text, allow_landline=True)
    except InvalidPhone:
        return None
    return Q(phone=phone) | Q(phone2=phone)


def other_branch_hint(user: User, q: str) -> list[str]:
    """Branch codes where an exact identifier exists outside the user's branches. No names."""
    cond = exact_lookup_filter(q) if q else None
    if cond is None:
        return []
    visible = allowed_branch_ids(user)
    codes = (
        Patient.objects.filter(cond)
        .exclude(branch_id__in=visible)
        .values_list("branch__code", flat=True)
        .distinct()
    )
    return sorted(codes)


def branch_by_id(branch_id: int) -> Branch | None:
    return Branch.objects.filter(pk=branch_id).first()
