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
from apps.core.permissions import require_money_edit
from apps.core.permissions_registry import P
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit
from apps.insurance.models import Company
from apps.insurance.selectors import in_contract
from apps.patients.models import Patient, PatientFileCounter, PayerType
from apps.patients.normalize import (
    InvalidCardNumber,
    InvalidNationalId,
    InvalidPhone,
    normalize_card_number,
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
    "payer_type",
    "company_id",
    "medical_card_number",
    "card_expiry",
    "coverage_percent_bp",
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


def _check(
    data: dict[str, Any], *, today: date | None = None, current_company_id: int | None = None
) -> dict[str, Any]:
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
    _check_payer(out, errors, today=today, current_company_id=current_company_id)
    if errors:
        raise ValidationFailed("Some fields are invalid.", field_errors=errors)
    out["name_search"] = normalize_name(name)
    return out


def _check_payer(
    out: dict[str, Any],
    errors: dict[str, list[str]],
    *,
    today: date | None,
    current_company_id: int | None,
) -> None:
    """Cash: no company, no card. Corporate: an active company in contract and a card number. An
    unchanged company is not re-checked, so editing an address does not trip on an expired
    contract."""
    payer = out.get("payer_type") or PayerType.CASH
    out["payer_type"] = payer
    company_id = out.get("company_id")
    card_raw = str(out.get("medical_card_number") or "").strip()
    if payer == PayerType.CASH:
        if company_id or card_raw:
            errors["payer_type"] = ["A cash patient has no company or card number."]
        if out.get("coverage_percent_bp") not in (None, 10_000):
            errors["coverage_percent"] = ["المريض النقدي لا يغطيه أي شركة."]
        out["company_id"], out["medical_card_number"] = None, ""
        out["coverage_percent_bp"] = 10_000
        return
    if not company_id:
        errors["company"] = ["Choose the company."]
        return
    company = Company.objects.filter(pk=company_id).first()
    if company is None:
        errors["company"] = ["Unknown company."]
        return
    if company.pk != current_company_id:
        if not company.is_active:
            errors["company"] = ["This company is not active."]
        elif not in_contract(company, today or timezone.localdate()):
            errors["company"] = ["This company has no contract in force today."]
    try:
        out["medical_card_number"] = normalize_card_number(card_raw)
    except InvalidCardNumber as exc:
        errors["medical_card_number"] = [str(exc)]
    coverage = out.get("coverage_percent_bp")
    if coverage is None:
        out["coverage_percent_bp"] = 10_000  # the card covers the whole listed price by default
    elif not 0 <= int(coverage) <= 10_000:
        errors["coverage_percent"] = ["نسبة التغطية: رقم من 0 إلى 100."]
    elif company.kind == "percent" and int(coverage) != 10_000:
        # A percent company takes its share of the center price; the card has no percent of its own.
        errors["coverage_percent"] = [
            "شركة النسبة تتحمل حصتها من سعر المركز، فلا نسبة على البطاقة."
        ]


def _card_taken(company_id: int | None, card: str, exclude_pk: int | None = None) -> bool:
    if not company_id or not card:
        return False
    rows = Patient.objects.filter(company_id=company_id, medical_card_number=card)
    return (rows.exclude(pk=exclude_pk) if exclude_pk else rows).exists()


def _refuse_taken_card(company_id: int | None, card: str, exclude_pk: int | None = None) -> None:
    if _card_taken(company_id, card, exclude_pk):
        raise ValidationFailed(
            "That card number is already registered for this company.",
            field_errors={"medical_card_number": ["Already registered for this company."]},
            code="duplicate_card",
        )


def _summary(patient: Patient) -> dict[str, Any]:
    return {
        "id": patient.pk,
        "file_number": patient.file_number,
        "full_name": patient.full_name,
        "phone": patient.phone,
        "branch": patient.branch.code,
    }


MATCH_KEYS = ("national_id", "phone")


def find_duplicates(
    user: User, *, phone: str, phone2: str, national_id: str | None, exclude_pk: int | None = None
) -> tuple[list[dict], list[dict], bool]:
    """Matches by canonical phone or national ID, anywhere in the center.

    Returns (visible matches with their summary, one hint for matches in branches the user cannot
    see (what matched and an empty branch, never which one or how many, no identity), whether any
    match is a national-ID match)."""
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
            hidden.append({"branch": "", "matched_on": matched})
    if hidden:  # one neutral entry, so the caller cannot count the hidden files or branches
        hidden = [
            {
                "branch": "",
                "matched_on": [m for m in MATCH_KEYS if any(m in h["matched_on"] for h in hidden)],
            }
        ]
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
    _refuse_taken_card(clean["company_id"], clean["medical_card_number"])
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
    payer_change_reason: str = "",
    ip: str | None = None,
) -> Patient:
    patient = _lock_patient(user, patient.pk)
    before = snapshot(patient)
    _require_medical_rights(user, changes, current=patient)
    merged = {f: getattr(patient, f) for f in EDITABLE_FIELDS if f != "family_of_id"}
    merged.update({k: v for k, v in changes.items() if k in merged})
    if changes.get("payer_type") == PayerType.CASH:
        # Switching to cash is the user's explicit change: the old company, card and coverage go
        # with it, so a card that covered part of the price does not leave a cash patient covered.
        merged["company_id"], merged["medical_card_number"] = None, ""
        merged["coverage_percent_bp"] = 10_000
    clean = _check(merged, current_company_id=patient.company_id)
    payer_changed = (clean["payer_type"], clean["company_id"]) != (
        patient.payer_type,
        patient.company_id,
    )
    card_changed = clean["medical_card_number"] != patient.medical_card_number
    coverage_changed = clean["coverage_percent_bp"] != patient.coverage_percent_bp
    if payer_changed or coverage_changed:
        require_money_edit(user)  # the company and its coverage are the insurance part
    if payer_changed or card_changed or coverage_changed:
        _guard_payer_change(
            patient, clean, payer_changed, payer_change_reason, coverage_changed=coverage_changed
        )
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
        reason=payer_change_reason.strip() if payer_changed or coverage_changed else "",
        ip=ip,
    )
    return patient


def _guard_payer_change(
    patient: Patient,
    clean: dict[str, Any],
    payer_changed: bool,
    reason: str,
    *,
    coverage_changed: bool = False,
) -> None:
    """MONEY-RULES 26 and 33: a later payer, card or coverage change needs a reason, and none of
    them while a draft invoice is open (it was priced for the old payer; nothing is silently
    re-priced)."""
    from apps.billing.models import Invoice, InvoiceStatus

    if (payer_changed or coverage_changed) and len(reason.strip()) < 3:
        raise ValidationFailed(
            "Changing who pays or what the card covers needs a reason.",
            field_errors={"payer_change_reason": ["Required."]},
            code="payer_reason_required",
        )
    if Invoice.objects.filter(patient=patient, status=InvoiceStatus.DRAFT).exists():
        raise InvariantViolation(
            "This patient has a draft invoice. Issue or delete it before changing the payer.",
            code="payer_change_with_draft",
        )
    _lock_creation()
    _refuse_taken_card(clean["company_id"], clean["medical_card_number"], patient.pk)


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
