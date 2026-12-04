"""Patient writes: create (with file number and duplicate guard), update, soft delete."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.errors import (
    DomainError,
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, Branch, User
from apps.core.permissions_registry import P
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit
from apps.patients.models import Patient, PatientFileCounter
from apps.patients.normalize import (
    InvalidNationalId,
    InvalidPhone,
    normalize_name,
    normalize_phone,
    parse_national_id,
)
from apps.patients.selectors import patients_for_user

MAX_FILE_NUMBER = 999_999
EDITABLE_FIELDS = (
    "full_name",
    "phone_raw",
    "phone2_raw",
    "national_id",
    "birth_date",
    "gender",
    "address",
    "source",
    "family_of_id",
    "allergies",
    "chronic_conditions",
    "current_medication",
    "is_pregnant",
    "is_smoker",
    "medical_notes",
    "notes",
)
MEDICAL_WRITE_FIELDS = (
    "allergies",
    "chronic_conditions",
    "current_medication",
    "is_pregnant",
    "is_smoker",
    "medical_notes",
)
AUDITED_FIELDS = EDITABLE_FIELDS + ("phone", "phone2")


class DuplicatePatient(DomainError):
    status_code = 409
    default_code = "duplicate_patient"


def snapshot(patient: Patient) -> dict[str, Any]:
    out: dict[str, Any] = {"file_number": patient.file_number}
    for field in AUDITED_FIELDS:
        value = getattr(patient, field)
        out[field] = value.isoformat() if isinstance(value, date) else value
    return out


def next_file_number(branch: Branch) -> str:
    """Take the next number for a branch. Call inside a transaction: the row lock is held until
    it ends, so concurrent creators queue here instead of colliding."""
    PatientFileCounter.objects.get_or_create(branch=branch)
    counter = PatientFileCounter.objects.select_for_update().get(branch=branch)
    if counter.last_number >= MAX_FILE_NUMBER:
        raise InvariantViolation(
            "This branch has used all its file numbers.", code="file_numbers_exhausted"
        )
    counter.last_number += 1
    counter.save(update_fields=["last_number"])
    return f"{branch.code}-{counter.last_number:06d}"


def _check(data: dict[str, Any], *, today: date | None = None) -> dict[str, Any]:
    """Validate and derive canonical values. Raises ValidationFailed with per-field messages;
    never repairs a wrong value."""
    errors: dict[str, list[str]] = {}
    out = dict(data)

    name = " ".join(str(data.get("full_name", "")).split())
    if len(name) < 3 or len(name.split()) < 2:
        errors["full_name"] = ["Enter the full name (at least two names)."]
    out["full_name"] = name

    try:
        out["phone"] = normalize_phone(data.get("phone_raw", ""))
    except InvalidPhone as exc:
        errors["phone_raw"] = [str(exc)]
    raw2 = (data.get("phone2_raw") or "").strip()
    out["phone2"] = ""
    if raw2:
        try:
            out["phone2"] = normalize_phone(raw2, allow_landline=True)
        except InvalidPhone as exc:
            errors["phone2_raw"] = [str(exc)]
        else:
            if out["phone2"] == out.get("phone"):
                errors["phone2_raw"] = ["Same as the first phone."]
    out["phone2_raw"] = raw2

    today = today or timezone.localdate()
    birth = data.get("birth_date")
    if birth is not None and not (date(1900, 1, 1) <= birth <= today):
        errors["birth_date"] = ["Birth date must be between 1900 and today."]

    nid = (data.get("national_id") or "").strip() or None
    out["national_id"] = nid
    if nid:
        try:
            nid, born, gender = parse_national_id(nid)
        except InvalidNationalId as exc:
            errors["national_id"] = [str(exc)]
        else:
            out["national_id"] = nid
            if birth is not None and birth != born:
                errors["birth_date"] = ["Does not match the national ID."]
            if data.get("gender") and data["gender"] != gender:
                errors["gender"] = ["Does not match the national ID."]
    if errors:
        raise ValidationFailed("Some fields are invalid.", field_errors=errors)
    out["name_search"] = normalize_name(name)
    return out


def _summary(patient: Patient) -> dict[str, Any]:
    return {
        "id": patient.pk,
        "file_number": patient.file_number,
        "full_name": patient.full_name,
        "phone": patient.phone,
        "branch": patient.branch.code,
    }


def find_duplicates(
    user: User, *, phone: str, phone2: str, national_id: str | None, exclude_pk: int | None = None
) -> tuple[list[dict], list[dict], bool]:
    """Matches by canonical phone or national ID, anywhere in the center.

    Returns (visible matches with their summary, hints for matches in branches the user cannot
    see (branch code and what matched, no identity), whether any match is a national-ID match)."""
    from django.db.models import Q

    cond = Q(phone__in=[p for p in (phone, phone2) if p]) | Q(
        phone2__in=[p for p in (phone, phone2) if p]
    )
    if national_id:
        cond |= Q(national_id=national_id)
    rows = Patient.objects.select_related("branch").filter(cond)
    if exclude_pk:
        rows = rows.exclude(pk=exclude_pk)
    visible_ids = allowed_branch_ids(user)
    visible, hidden, id_match = [], [], False
    for row in rows.order_by("id")[:20]:
        matched = []
        if national_id and row.national_id == national_id:
            matched.append("national_id")
            id_match = True
        if {row.phone, row.phone2} & {p for p in (phone, phone2) if p}:
            matched.append("phone")
        if row.branch_id in visible_ids:
            visible.append({**_summary(row), "matched_on": matched})
        else:
            hidden.append({"branch": row.branch.code, "matched_on": matched})
    return visible, hidden, id_match


def _raise_duplicate(visible, hidden, id_match):
    raise DuplicatePatient(
        "This patient already exists." if id_match else "This phone number is already on a file.",
        code="duplicate_patient",
        details={
            "matches": visible,
            "found_in_other_branches": hidden,
            # A shared phone can be a family member; a shared national ID never can.
            "can_override": not id_match,
        },
    )


def _lock_creation() -> None:
    """Serialise patient creation. Phones are not unique in the database (a family may share one),
    so the duplicate check and the insert must not interleave: the second creator waits here until
    the first commits, then its check sees the new row. Branch rows are locked in id order, so two
    creators can never deadlock, and the lock ends with the surrounding transaction. Creation is a
    few per minute per clinic, so one queue is cheaper than a per-phone lock table."""
    list(Branch.objects.select_for_update().order_by("id").values_list("id", flat=True))


def create_patient(**kwargs: Any) -> Patient:
    with transaction.atomic():
        return _create_patient(**kwargs)


def _resolve_branch(user: User, branch: Branch | None) -> Branch:
    allowed = allowed_branch_ids(user)
    if branch is None:
        if len(allowed) != 1:
            raise ValidationFailed(
                "Choose a branch.", field_errors={"branch": ["Required."]}, code="branch_required"
            )
        branch = Branch.objects.get(pk=next(iter(allowed)))
    if branch.pk not in allowed:
        raise PermissionDeniedForRole("No access to that branch.", code="branch_not_allowed")
    return branch


@transaction.atomic
def _create_patient(
    *,
    user: User,
    data: dict[str, Any],
    branch: Branch | None = None,
    family_of: Patient | None = None,
    shared_phone_confirmed: bool = False,
    ip: str | None = None,
) -> Patient:
    branch = _resolve_branch(user, branch)
    _require_medical_rights(user, data)
    clean = _check(data)
    _lock_creation()
    visible, hidden, id_match = find_duplicates(
        user, phone=clean["phone"], phone2=clean["phone2"], national_id=clean["national_id"]
    )
    override = (shared_phone_confirmed or family_of is not None) and not id_match
    if (visible or hidden) and not override:
        _raise_duplicate(visible, hidden, id_match)
    fields = {
        k: v for k, v in clean.items() if k in EDITABLE_FIELDS + ("phone", "phone2", "name_search")
    }
    fields.pop("family_of_id", None)
    try:
        with transaction.atomic():  # savepoint: the partial unique index can still lose a race
            patient = Patient.objects.create(
                branch=branch,
                file_number=next_file_number(branch),
                family_of=family_of,
                created_by=user,
                updated_by=user,
                **fields,
            )
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        if getattr(diag, "constraint_name", None) != "uniq_live_patient_national_id":
            raise
        visible, hidden, id_match = find_duplicates(
            user, phone=clean["phone"], phone2=clean["phone2"], national_id=clean["national_id"]
        )
        _raise_duplicate(visible, hidden, True)
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="patient",
        object_id=patient.pk,
        after=snapshot(patient),
        ip=ip,
    )
    return patient


def _lock_patient(user: User, pk: int) -> Patient:
    """Re-read a patient for writing, inside the caller's allowed branches. A row that vanished
    or sits in another branch is the same 404 as any missing patient."""
    patient = patients_for_user(user).select_for_update(of=("self",)).filter(pk=pk).first()
    if patient is None:
        raise NotFoundInBranch("Not found.")
    return patient


def _require_medical_rights(user: User, data: dict[str, Any], *, current: Patient | None = None):
    """Writing the medical file needs patients.medical, not just patients.write."""
    if user.has_permission_code(P.PATIENTS_MEDICAL):
        return
    for field in MEDICAL_WRITE_FIELDS:
        if field not in data:
            continue
        old = getattr(current, field) if current is not None else None
        if data[field] != old and not (data[field] in ("", None) and old in ("", None)):
            raise PermissionDeniedForRole(
                "Editing the medical file needs medical access.", code="medical_not_allowed"
            )


def get_patient_for_user(user: User, pk: int) -> Patient:
    """A patient in the user's branches, or the same 404 as a patient that does not exist."""
    patient = patients_for_user(user).filter(pk=pk).first()
    if patient is None:
        raise NotFoundInBranch("Not found.")
    return patient


@transaction.atomic
def update_patient(
    *,
    user: User,
    patient: Patient,
    changes: dict[str, Any],
    shared_phone_confirmed: bool = False,
    ip: str | None = None,
) -> Patient:
    patient = _lock_patient(user, patient.pk)
    before = snapshot(patient)
    _require_medical_rights(user, changes, current=patient)
    merged = {f: getattr(patient, f) for f in EDITABLE_FIELDS if f != "family_of_id"}
    merged.update({k: v for k, v in changes.items() if k in merged})
    clean = _check(merged)
    if {"phone_raw", "phone2_raw", "national_id"} & set(changes):
        visible, hidden, id_match = find_duplicates(
            user,
            phone=clean["phone"],
            phone2=clean["phone2"],
            national_id=clean["national_id"],
            exclude_pk=patient.pk,
        )
        if (visible or hidden) and (id_match or not shared_phone_confirmed):
            _raise_duplicate(visible, hidden, id_match)
    for field in EDITABLE_FIELDS:
        if field == "family_of_id":
            continue
        setattr(patient, field, clean[field])
    patient.phone, patient.phone2, patient.name_search = (
        clean["phone"],
        clean["phone2"],
        clean["name_search"],
    )
    after = snapshot(patient)
    if before == after:
        return patient
    patient.updated_by = user
    try:
        with transaction.atomic():
            patient.save()
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        if getattr(diag, "constraint_name", None) != "uniq_live_patient_national_id":
            raise
        _raise_duplicate(
            *find_duplicates(
                user,
                phone=clean["phone"],
                phone2=clean["phone2"],
                national_id=clean["national_id"],
                exclude_pk=patient.pk,
            )[:2],
            True,
        )
    keys = [k for k in after if before.get(k) != after.get(k)]
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=patient.branch,
        object_type="patient",
        object_id=patient.pk,
        before={k: before.get(k) for k in keys},
        after={k: after[k] for k in keys},
        ip=ip,
    )
    return patient


@transaction.atomic
def delete_patient(*, user: User, patient: Patient, reason: str, ip: str | None = None) -> None:
    if not reason.strip():
        raise ValidationFailed(
            "A reason is required to delete a patient file.",
            code="reason_required",
            field_errors={"reason": ["Required."]},
        )
    patient = _lock_patient(user, patient.pk)
    before = snapshot(patient)
    patient.is_deleted = True
    patient.deleted_at = timezone.now()
    patient.deleted_by = user
    patient.updated_by = user
    patient.save()
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=patient.branch,
        object_type="patient",
        object_id=patient.pk,
        before=before,
        reason=reason.strip(),
        ip=ip,
    )
