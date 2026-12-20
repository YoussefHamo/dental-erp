"""Branch-scoped patient read selectors."""

from __future__ import annotations

from django.db.models import Q

from apps.core.errors import NotFoundInBranch
from apps.core.models import User
from apps.core.permissions import require_branch_access
from apps.patients.models import Patient
from apps.patients.normalize import normalize_name


def search_patients(
    *,
    user: User,
    branch_id: int,
    query: str = "",
    limit: int = 20,
) -> list[Patient]:
    branch = require_branch_access(user, branch_id)
    capped = max(1, min(limit, 50))
    qs = Patient.objects.filter(branch=branch).select_related("branch")
    raw_q = (query or "").strip()
    if raw_q:
        norm_q = normalize_name(raw_q)
        digits = "".join(
            ch for ch in raw_q.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")) if ch.isdigit()
        )
        cond = Q(normalized_name__icontains=norm_q) | Q(file_number__icontains=raw_q)
        if digits:
            cond |= Q(phone__icontains=digits)
        qs = qs.filter(cond)
    return list(qs.order_by("full_name", "id")[:capped])


def get_patient_for_booking(*, user: User, patient_id: int, branch_id: int) -> Patient:
    branch = require_branch_access(user, branch_id)
    patient = Patient.objects.filter(pk=patient_id, branch=branch).select_related("branch").first()
    if patient is None:
        raise NotFoundInBranch("المريض غير موجود في هذا الفرع", code="patient_not_found")
    return patient
