"""Patient reads. Branch scoping goes through `core.selectors.for_user` and nowhere else."""

from __future__ import annotations

import re

from django.db.models import Prefetch, Q, QuerySet

from apps.core.models import AuditLog, Branch, User
from apps.core.selectors import allowed_branch_ids, audit_logs_for_user, for_user
from apps.patients.models import (
    Consent,
    Patient,
    PatientDocument,
    Prescription,
    PrescriptionDrug,
)
from apps.patients.normalize import (
    InvalidPhone,
    ascii_digits,
    normalize_name,
    normalize_phone,
)

# A file number is the branch code and the number: BR-000123 in a fresh install, and longer
# numbers where a branch has been running (MI-120030032). Nine digits is the width the live data
# uses; the desk searches by it constantly (Youssef, 6 Dec).
FILE_NUMBER = re.compile(r"^([A-Za-z]{2})[\s\-]*(\d{1,9})$")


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
        # Six digits is the padded form a branch starts from; anything longer is the number as it
        # was issued. A partial code stays exact, so it finds nothing instead of guessing.
        digits = match.group(2)
        code = match.group(1).upper()
        number = f"{code}-{int(digits):06d}" if len(digits) <= 6 else f"{code}-{digits}"
        return Q(file_number=number)
    compact = re.sub(r"[\s\-+]", "", text)
    if compact.isdigit():
        if len(compact) == 14:
            return Q(national_id=compact)
        sequence = Q(file_number__endswith=f"-{int(compact):06d}") if len(compact) <= 6 else Q()
        if len(compact) < 4 or (compact.startswith("00") and len(compact) <= 6):
            return sequence  # 3 or 000003: a file sequence number, too short to be a phone
        fragment = _phone_fragment(compact)
        if len(fragment) == 10:
            # A whole national number. The column holds the canonical +20 number, so a ten-digit
            # fragment can only match at the start: the btree pattern index answers it instead of
            # a scan over every patient in the branch. Same rows as `contains` found before.
            cond = Q(phone__startswith=f"+20{fragment}") | Q(phone2__startswith=f"+20{fragment}")
        else:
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
        digits = match.group(2)
        code = match.group(1).upper()
        return Q(
            file_number=f"{code}-{int(digits):06d}" if len(digits) <= 6 else f"{code}-{digits}"
        )
    compact = re.sub(r"[\s\-+]", "", text)
    if compact.isdigit() and len(compact) == 14:
        return Q(national_id=compact)
    try:
        phone = normalize_phone(text, allow_landline=True)
    except InvalidPhone:
        return None
    return Q(phone=phone) | Q(phone2=phone)


def other_branch_hint(user: User, q: str) -> list[str]:
    """A single empty code when an exact identifier exists outside the user's branches. The caller
    cannot see those branches, so the hint says one exists, never which or how many. No names."""
    cond = exact_lookup_filter(q) if q else None
    if cond is None:
        return []
    visible = allowed_branch_ids(user)
    codes = (
        Patient.objects.filter(cond)
        .exclude(branch_id__in=visible)
        .values_list("branch_id", flat=True)
        .distinct()
    )
    return [""] if codes else []


def branch_by_id(branch_id: int) -> Branch | None:
    return Branch.objects.filter(pk=branch_id).first()


def documents_for_user(user: User) -> QuerySet[PatientDocument]:
    """X-rays and other files on the patient's medical file, newest first."""
    return for_user(PatientDocument.objects.select_related("patient", "created_by"), user).order_by(
        "-taken_on", "-id"
    )


def prescriptions_for_user(user: User) -> QuerySet[Prescription]:
    return for_user(
        Prescription.objects.select_related("patient", "doctor").prefetch_related(
            Prefetch("drugs", queryset=PrescriptionDrug.objects.order_by("position", "id"))
        ),
        user,
    )


def consents_for_user(user: User) -> QuerySet[Consent]:
    return for_user(Consent.objects.select_related("patient", "taken_by"), user)


def patient_audit(user: User, patient: Patient) -> QuerySet[AuditLog]:
    """Every audit row about this patient or about anything on their file, newest first.

    There is one audit store (core.AuditLog) and this only reads it: the object types below are
    the ones a patient owns. Rows stay branch-scoped by the caller's own branches."""
    from apps.appointments.models import Appointment
    from apps.billing.models import Invoice
    from apps.chart.models import ToothEntry
    from apps.insurance.models import ApprovalRequest

    owned = {
        "chart.ToothEntry": ToothEntry.objects.filter(patient=patient),
        "invoice": Invoice.objects.filter(patient=patient),
        "appointment": Appointment.objects.filter(patient=patient),
        "insurance.ApprovalRequest": ApprovalRequest.objects.filter(patient=patient),
        "patient_document": PatientDocument.all_objects.filter(patient=patient),
        "prescription": Prescription.objects.filter(patient=patient),
        "consent": Consent.objects.filter(patient=patient),
    }
    match = Q(object_type="patient", object_id=str(patient.pk))
    for object_type, rows in owned.items():
        ids = [str(pk) for pk in rows.values_list("pk", flat=True)]
        if ids:
            match |= Q(object_type=object_type, object_id__in=ids)
    return audit_logs_for_user(user).filter(match)
