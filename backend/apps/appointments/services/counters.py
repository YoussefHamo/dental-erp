"""Clinics as rows, and counters as the named groups of them a branch works in.

A clinic used to be nothing but the number on a doctor's hours row. It is a row of its own because
two clinics can share a number and only their names tell them apart. A counter is a named list of
clinics inside one branch: the place a person sits for their shift, and what the day view opens on.
It is organisation for the screen and never a rule about booking - any staff member books any
clinic in the branch, whatever counter they are sitting at (Youssef, 6 Dec).
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.appointments.models import Clinic, Counter, CounterClinic, DoctorHours
from apps.appointments.services.settings import _branch_for
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.permissions_registry import RoleCode
from apps.core.selectors import allowed_branch_ids
from apps.core.services.audit import record_audit

NAME_MAX = 60


def _name(value: str) -> str:
    """A clinic or counter name, trimmed, with the two refusals the screens can explain."""
    name = (value or "").strip()
    if not name:
        raise ValidationFailed(
            "الاسم مطلوب.", code="name_required", field_errors={"name": ["مطلوب"]}
        )
    if len(name) > NAME_MAX:
        raise ValidationFailed(
            f"الاسم أطول من {NAME_MAX} حرف.",
            code="name_too_long",
            field_errors={"name": [str(NAME_MAX)]},
        )
    return name


def _next_order(model, branch_id: int) -> int:
    last = (
        model.objects.filter(branch_id=branch_id)
        .order_by("-sort_order")
        .values_list("sort_order", flat=True)
        .first()
    )
    return (last or 0) + 1


def clinic_out(clinic: Clinic) -> dict:
    return {"id": clinic.pk, "name": clinic.name_ar, "sort_order": clinic.sort_order}


def counter_out(counter: Counter) -> dict:
    return {
        "id": counter.pk,
        "name": counter.name_ar,
        "sort_order": counter.sort_order,
        "clinic_ids": [
            row.clinic_id for row in counter.rows.order_by("position", "id").select_related(None)
        ],
    }


def clinics_in_branch(branch_id: int) -> list[Clinic]:
    return list(Clinic.objects.filter(branch_id=branch_id).order_by("sort_order", "id"))


def counters_in_branch(branch_id: int) -> list[Counter]:
    return list(Counter.objects.filter(branch_id=branch_id).order_by("sort_order", "id"))


def _clinic_for(user: User, clinic_id: int) -> Clinic:
    clinic = Clinic.objects.filter(pk=clinic_id).first()
    if clinic is None or clinic.branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    return clinic


def _counter_for(user: User, counter_id: int) -> Counter:
    counter = Counter.objects.filter(pk=counter_id).first()
    if counter is None or counter.branch_id not in allowed_branch_ids(user):
        raise NotFoundInBranch("Not found.")
    return counter


def create_clinic(
    *, user: User, branch_id: int, name_ar: str, sort_order: int | None = None, ip=None
) -> Clinic:
    branch = _branch_for(user, branch_id)
    name = _name(name_ar)
    try:
        with transaction.atomic():
            clinic = Clinic.objects.create(
                branch=branch,
                name_ar=name,
                sort_order=sort_order if sort_order is not None else _next_order(Clinic, branch.pk),
                created_by=user,
            )
    except IntegrityError as exc:
        raise ValidationFailed(
            f"فيه عيادة اسمها {name} في الفرع ده.",
            code="clinic_name_taken",
            field_errors={"name": [name]},
        ) from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="appointments.clinic",
        object_id=clinic.pk,
        after={"name": name, "sort_order": clinic.sort_order},
        ip=ip,
    )
    return clinic


def rename_clinic(*, user: User, clinic_id: int, name_ar: str, ip=None) -> Clinic:
    clinic = _clinic_for(user, clinic_id)
    name = _name(name_ar)
    before = clinic.name_ar
    if name == before:
        return clinic
    try:
        with transaction.atomic():
            clinic.name_ar = name
            clinic.updated_by = user
            clinic.save(update_fields=["name_ar", "updated_by", "updated_at"])
    except IntegrityError as exc:
        raise ValidationFailed(
            f"فيه عيادة اسمها {name} في الفرع ده.",
            code="clinic_name_taken",
            field_errors={"name": [name]},
        ) from exc
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=clinic.branch,
        object_type="appointments.clinic",
        object_id=clinic.pk,
        before={"name": before},
        after={"name": name},
        ip=ip,
    )
    return clinic


def delete_clinic(*, user: User, clinic_id: int, ip=None) -> Clinic:
    """Refused while any doctor's week points at the clinic, deleted weeks included.

    A week that is deleted today can be restored tomorrow, and it would come back naming a clinic
    that no longer exists. Renaming is the escape hatch for a clinic that is genuinely in use.
    """
    clinic = _clinic_for(user, clinic_id)
    busy = (
        DoctorHours.all_objects.filter(clinic=clinic)
        .select_related("doctor")
        .order_by("is_deleted", "id")
        .first()
    )
    if busy is not None:
        doctor = busy.doctor.full_name
        raise InvariantViolation(
            f"الدكتور {doctor} ليه جدول في العيادة دي. غيّر جدوله الأول أو غيّر اسم العيادة.",
            code="clinic_in_use",
            details={"doctor_id": busy.doctor_id, "doctor": doctor},
        )
    for row in CounterClinic.objects.filter(clinic=clinic):
        row.delete()
    clinic.is_deleted = True
    clinic.deleted_at = timezone.now()
    clinic.deleted_by = user
    clinic.save(update_fields=["is_deleted", "deleted_at", "deleted_by", "updated_at"])
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=clinic.branch,
        object_type="appointments.clinic",
        object_id=clinic.pk,
        before={"name": clinic.name_ar},
        ip=ip,
    )
    return clinic


def create_counter(
    *, user: User, branch_id: int, name_ar: str, clinic_ids: list[int] | None = None, ip=None
) -> Counter:
    branch = _branch_for(user, branch_id)
    name = _name(name_ar)
    try:
        with transaction.atomic():
            counter = Counter.objects.create(
                branch=branch,
                name_ar=name,
                sort_order=_next_order(Counter, branch.pk),
                created_by=user,
            )
            if clinic_ids:
                _write_clinics(counter, clinic_ids)
    except IntegrityError as exc:
        raise ValidationFailed(
            f"فيه كونتر اسمه {name} في الفرع ده.",
            code="counter_name_taken",
            field_errors={"name": [name]},
        ) from exc
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=branch,
        object_type="appointments.counter",
        object_id=counter.pk,
        after={"name": name, "clinic_ids": list(clinic_ids or [])},
        ip=ip,
    )
    return counter


def rename_counter(*, user: User, counter_id: int, name_ar: str, ip=None) -> Counter:
    counter = _counter_for(user, counter_id)
    name = _name(name_ar)
    before = counter.name_ar
    if name == before:
        return counter
    try:
        with transaction.atomic():
            counter.name_ar = name
            counter.updated_by = user
            counter.save(update_fields=["name_ar", "updated_by", "updated_at"])
    except IntegrityError as exc:
        raise ValidationFailed(
            f"فيه كونتر اسمه {name} في الفرع ده.",
            code="counter_name_taken",
            field_errors={"name": [name]},
        ) from exc
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=counter.branch,
        object_type="appointments.counter",
        object_id=counter.pk,
        before={"name": before},
        after={"name": name},
        ip=ip,
    )
    return counter


def _write_clinics(counter: Counter, clinic_ids: list[int]) -> None:
    """The counter's clinics, in the order given. The list replaces what was there."""
    wanted = list(dict.fromkeys(int(c) for c in clinic_ids))
    if not wanted:
        raise ValidationFailed("اختار عيادة واحدة على الأقل للكونتر.", code="counter_needs_clinic")
    rows = {c.pk: c for c in Clinic.objects.filter(pk__in=wanted)}
    for clinic_id in wanted:
        clinic = rows.get(clinic_id)
        if clinic is None or clinic.branch_id != counter.branch_id:
            raise ValidationFailed(
                "العيادة دي مش في الفرع.",
                code="clinic_not_in_branch",
                field_errors={"clinics": [str(clinic_id)]},
            )
    CounterClinic.objects.filter(counter=counter).delete()
    CounterClinic.objects.bulk_create(
        [CounterClinic(counter=counter, clinic_id=cid, position=i) for i, cid in enumerate(wanted)]
    )


def set_counter_clinics(*, user: User, counter_id: int, clinic_ids: list[int], ip=None) -> Counter:
    counter = _counter_for(user, counter_id)
    before = counter_out(counter)["clinic_ids"]
    with transaction.atomic():
        _write_clinics(counter, clinic_ids)
        counter.updated_by = user
        counter.save(update_fields=["updated_by", "updated_at"])
    after = counter_out(counter)["clinic_ids"]
    if before != after:
        record_audit(
            action=AuditAction.UPDATE,
            actor=user,
            branch=counter.branch,
            object_type="appointments.counter",
            object_id=counter.pk,
            before={"clinic_ids": before},
            after={"clinic_ids": after},
            ip=ip,
        )
    return counter


def delete_counter(*, user: User, counter_id: int, ip=None) -> Counter:
    counter = _counter_for(user, counter_id)
    CounterClinic.objects.filter(counter=counter).delete()
    counter.is_deleted = True
    counter.deleted_at = timezone.now()
    counter.deleted_by = user
    counter.save(update_fields=["is_deleted", "deleted_at", "deleted_by", "updated_at"])
    record_audit(
        action=AuditAction.SOFT_DELETE,
        actor=user,
        branch=counter.branch,
        object_type="appointments.counter",
        object_id=counter.pk,
        before={"name": counter.name_ar},
        ip=ip,
    )
    return counter


def reorder_counters(
    *, user: User, branch_id: int, counter_ids: list[int], ip=None
) -> list[Counter]:
    """The branch's counters in the order given. Every live counter has to be in the list."""
    branch = _branch_for(user, branch_id)
    live = {c.pk: c for c in Counter.objects.filter(branch=branch)}
    wanted = [int(c) for c in counter_ids]
    if sorted(wanted) != sorted(live):
        raise ValidationFailed(
            "الترتيب لازم يشمل كل الكونترات مرة واحدة.",
            code="counter_order_incomplete",
            field_errors={"counters": [str(c) for c in wanted]},
        )
    with transaction.atomic():
        for index, counter_id in enumerate(wanted):
            counter = live[counter_id]
            if counter.sort_order != index:
                counter.sort_order = index
                counter.updated_by = user
                counter.save(update_fields=["sort_order", "updated_by", "updated_at"])
    record_audit(
        action=AuditAction.UPDATE,
        actor=user,
        branch=branch,
        object_type="appointments.counter",
        after={"order": wanted},
        ip=ip,
    )
    return counters_in_branch(branch.pk)


def shift_counter_id(user: User, branch_id: int) -> int | None:
    """The counter of this person's open shift in this branch, or None.

    None is normal: a person with no shift open, a shift opened before counters existed, or a
    branch that runs no counters at all. Every caller treats it as "show everything".
    """
    from apps.billing.models import Shift

    return (
        Shift.objects.filter(user=user, branch_id=branch_id, closed_at__isnull=True)
        .values_list("counter_id", flat=True)
        .first()
    )


def resolve_counter(user: User, branch_id: int, raw) -> Counter | None:
    """Which counter the day view opens on.

    No choice made: a manager or the owner sees the whole branch, and anyone else sees the counter
    on their own open shift - the place they are sitting. No open shift, no counter on it, or a
    branch with no counters all mean the whole branch, which is what the day view did before
    counters existed. An explicit choice, including "all", is taken as given: switching the view
    never moves anyone's shift. A choice that points at nothing - a deleted counter, an id from
    another branch, a hand-typed word - falls back to the whole branch, so a saved link still opens
    a day instead of an error.
    """
    if raw in (None, ""):
        role = user.role.code if user.role_id else ""
        if role in (RoleCode.OWNER.value, RoleCode.BRANCH_MANAGER.value):
            return None
        counter_id = shift_counter_id(user, branch_id)
        if counter_id is None:
            return None
        return Counter.objects.filter(pk=counter_id, branch_id=branch_id).first()
    if str(raw) == "all":
        return None
    try:
        counter_id = int(str(raw))
    except (TypeError, ValueError):
        return None
    # A counter that has been deleted, or an id from another branch, is a saved link that no longer
    # points at anything. The day opens on the whole branch rather than on an error banner and an
    # empty screen: the person is looking at their own branch either way, and nothing is written.
    return Counter.objects.filter(pk=counter_id, branch_id=branch_id).first()
