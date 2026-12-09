"""Chart writes: record a procedure on a tooth, change its status, set the tooth's own state."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import DoctorBilling, DoctorGrade
from apps.billing.services.common import today_cairo
from apps.billing.services.pricing import price_for
from apps.chart.models import (
    Dentition,
    PlanStatus,
    PriceSource,
    ProcedureStatus,
    ProcedureType,
    Surface,
    ToothCondition,
    ToothConditionRow,
    ToothEntry,
    TreatmentPlan,
    UndoRequest,
    UndoStatus,
)
from apps.core.errors import (
    InvariantViolation,
    NotFoundInBranch,
    PermissionDeniedForRole,
    ValidationFailed,
)
from apps.core.models import AuditAction, User
from apps.core.permissions_registry import P, RoleCode
from apps.core.services.audit import record_audit
from apps.core.services.notifications import holders_of, notify
from apps.insurance.models import CompanyKind
from apps.patients.models import Patient

# Teeth per quadrant: permanent 1-8, primary A-E (5).
_TEETH_PER_QUADRANT = {Dentition.PERMANENT: 8, Dentition.PRIMARY: 5}
_QUADRANTS = {Dentition.PERMANENT: (1, 2, 3, 4), Dentition.PRIMARY: (5, 6, 7, 8)}


def check_tooth(dentition: str, tooth: str) -> str:
    """FDI check: the quadrant must belong to the dentition and the tooth number must exist."""
    if dentition not in _TEETH_PER_QUADRANT:
        raise ValidationFailed("Unknown dentition.", code="bad_dentition")
    # ASCII only: Python's isdigit() also accepts Arabic-Indic digits, which no tooth has.
    if not isinstance(tooth, str) or re.fullmatch(r"[1-8][1-8]", tooth) is None:
        raise ValidationFailed("Tooth must be two ASCII digits.", code="bad_tooth")
    quadrant, number = int(tooth[0]), int(tooth[1])
    if quadrant not in _QUADRANTS[dentition] or not 1 <= number <= _TEETH_PER_QUADRANT[dentition]:
        raise ValidationFailed("No such tooth.", code="bad_tooth")
    return tooth


def _grade_for(entry: ToothEntry, user: User) -> DoctorGrade | None:
    """Whose grade prices this completion (MONEY-RULES 27).

    The completing person's own grade when that person is a billing doctor, otherwise the grade of
    the doctor already recorded on the entry. None means neither side is a billing doctor, which is
    a row with no doctor named for it rather than a row worth zero (Youssef, 07:53).
    """
    row = DoctorBilling.objects.select_related("grade").filter(doctor_id=user.pk).first()
    if row is None and entry.doctor_id is not None:
        row = (
            DoctorBilling.objects.select_related("grade").filter(doctor_id=entry.doctor_id).first()
        )
    return None if row is None else row.grade


def _treating_doctor(user: User) -> User | None:
    """Who the procedure belongs to as its doctor: whoever has a billing row (MONEY-RULES 27).

    A doctor is a person the center bills by grade, not a role name: a manager set up as a billing
    doctor who records or completes a procedure is its doctor, and nobody else is."""
    return user if DoctorBilling.objects.filter(doctor_id=user.pk).exists() else None


def _require_doctor_for_completion(user: User) -> None:
    """Spec 04: completing a procedure is a permission, held by the doctor role by default."""
    if not user.has_permission_code(P.CHART_COMPLETE):
        raise PermissionDeniedForRole("Only the doctor marks a procedure completed.")


def _duplicate_completion() -> InvariantViolation:
    return InvariantViolation(
        "الإجراء ده متسجل مكتمل على السن ده بالفعل. لو ده تكرار بالغلط الغِ التاني الأول.",
        code="entry_already_completed",
    )


def _create_entry(**fields) -> ToothEntry:
    """Create the entry, translating the database's own duplicate guard into a clear 409.

    The partial unique index is the second line of defence: the service refuses a duplicate, and
    this catches the race the service cannot see (reviewer, 5 Dec)."""
    from django.db import IntegrityError
    from django.db import transaction as db_transaction

    try:
        with db_transaction.atomic():
            return ToothEntry.objects.create(**fields)
    except IntegrityError as exc:
        if "one_live_completion" in str(exc):
            raise _duplicate_completion() from exc
        raise


@transaction.atomic
def record_entry(
    *,
    user: User,
    patient: Patient,
    dentition: str,
    tooth: str,
    procedure_type_id: int,
    surface: str = Surface.WHOLE,
    status: str = ProcedureStatus.PLANNED,
    note: str = "",
    plan_id: int | None = None,
    appointment_id: int | None = None,
    ip: str | None = None,
) -> ToothEntry:
    check_tooth(dentition, tooth)
    if status not in ProcedureStatus.values:
        raise ValidationFailed("Unknown status.", code="bad_status")
    if status in (ProcedureStatus.COMPLETED, ProcedureStatus.COMPLETED_OUTSIDE):
        _require_doctor_for_completion(user)
    if surface not in Surface.values:
        raise ValidationFailed("Unknown surface.", code="bad_surface")
    plan = None
    if plan_id is not None:
        plan = TreatmentPlan.objects.filter(pk=plan_id, patient=patient).first()
        if plan is None:
            raise ValidationFailed("Unknown treatment plan.", code="bad_plan")
        # An accepted or superseded plan is frozen: a change needs a new plan.
        if plan.status != PlanStatus.PROPOSED:
            raise ValidationFailed("This plan is no longer open.", code="plan_not_open")
    procedure_type = ProcedureType.objects.filter(pk=procedure_type_id, is_active=True).first()
    if procedure_type is None:
        raise ValidationFailed("Unknown procedure type.", code="bad_procedure_type")
    appointment = None
    if appointment_id is not None:
        # The visit must be one this user may see: the same rule the calendar applies, not a
        # looser one, so a doctor cannot chart into another doctor's appointment or another
        # branch's (Main, 5 Dec).
        from apps.appointments.selectors import appointments_for_user

        appointment = appointments_for_user(user).filter(pk=appointment_id, patient=patient).first()
        if appointment is None:
            raise ValidationFailed("Unknown visit for this patient.", code="bad_appointment")
    if status == ProcedureStatus.COMPLETED:
        # The lock that serialises completions for one patient: the duplicate check runs inside
        # it, so two requests arriving together cannot both pass before either writes
        # (reviewer, 5 Dec: two parallel POSTs made two entries and two charges).
        Patient.objects.select_for_update().get(pk=patient.pk)
    entry = _create_entry(
        patient=patient,
        branch_id=patient.branch_id,
        dentition=dentition,
        tooth=tooth,
        procedure_type=procedure_type,
        surface=surface,
        status=status,
        # The treating doctor is recorded when the person recording is a billing doctor; an owner
        # or manager planning a procedure does not become its doctor.
        doctor=_treating_doctor(user),
        plan=plan,
        appointment=appointment,
        # The day the guard keys on: the visit's own day when it came from the calendar, so a
        # filling three months ago does not block a real one today, and today's two paths still
        # collide (reviewer, 5 Dec).
        completed_at=timezone.now() if status == ProcedureStatus.COMPLETED else None,
        completed_on=(
            appointment.start.astimezone(CAIRO).date()
            if status == ProcedureStatus.COMPLETED and appointment is not None
            else today_cairo()
            if status == ProcedureStatus.COMPLETED
            else None
        ),
        note=note[:300],
        created_by=user,
        updated_by=user,
    )
    if entry.status == ProcedureStatus.COMPLETED:
        _refuse_double_completion(entry)
        _freeze_price(entry, user)
        _bill_the_completion(entry, user)
    record_audit(
        action="chart.entry.create",
        actor=user,
        branch=patient.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        after={
            "patient": patient.pk,
            "dentition": dentition,
            "tooth": tooth,
            "procedure_type": procedure_type.code,
            "surface": surface,
            "status": status,
        },
        ip=ip,
    )
    return entry


@transaction.atomic
def set_entry_status(
    *, user: User, entry: ToothEntry, status: str, reason: str | None = None, ip: str | None = None
) -> ToothEntry:
    if status not in ProcedureStatus.values:
        raise ValidationFailed("Unknown status.", code="bad_status")
    # Entering Completed is the clinician's call (chart.complete). Leaving it is the money side of
    # the same act, so chart.complete or chart.uncomplete answers for it (Youssef, 8 Dec). The undo
    # path (MONEY-RULES 37) is the other way out, and it still goes through apply_undo below.
    entering_completed = status in (ProcedureStatus.COMPLETED, ProcedureStatus.COMPLETED_OUTSIDE)
    was_completed = entry.status in (ProcedureStatus.COMPLETED, ProcedureStatus.COMPLETED_OUTSIDE)
    if entering_completed:
        _require_doctor_for_completion(user)
    elif was_completed and not (
        user.has_permission_code(P.CHART_COMPLETE) or user.has_permission_code(P.CHART_UNCOMPLETE)
    ):
        raise PermissionDeniedForRole(
            "Taking a completion back needs chart.complete or chart.uncomplete."
        )
    before = entry.status
    if before == status:
        return entry
    if was_completed and not entering_completed:
        # Company money leaves through the undo path or not at all (Youssef, 07:53): the reversal
        # line, the freeze moving onto it and the month's claim all happen there, and nothing on
        # this row can do that. The patient's own money is the bare status change.
        if _carries_company_money(entry):
            _undo_company_money(user=user, entry=entry, reason=reason, ip=ip)
            return entry
    note = (reason or "").strip()[:300]
    if before == ProcedureStatus.COMPLETED and entry.invoice_line_id is not None:
        # A wrong tooth is the doctor's to fix in the chair: while the draft is unissued and
        # nothing is paid, taking the completion back releases its line (Youssef, 5 Dec).
        from apps.billing.services.completed import release_completion_line

        if not release_completion_line(entry, actor=user, ip=ip):
            raise InvariantViolation(
                "This procedure is on an invoice. Void the invoice first.",
                code="entry_invoiced",
            )
        entry.refresh_from_db()
    if status == ProcedureStatus.COMPLETED:
        from apps.insurance.models import ApprovalRequest, ApprovalStatus

        if ApprovalRequest.objects.filter(
            entry=entry, status=ApprovalStatus.REQUESTED, is_deleted=False
        ).exists():
            raise InvariantViolation(
                "الإجراء مستني موافقة الشركة. استنى رد الشركة أو الغِ الطلب الأول.",
                code="approval_pending",
            )
    if status == ProcedureStatus.COMPLETED:
        # Stamped every time the status becomes completed, not only the first time: a completion
        # taken back and made again today is today's work, and a stamp left from two days ago
        # would put it outside the guard's day and charge the tooth twice (reviewer, 5 Dec).
        # Undoing a completion writes neither column, so the record of when the work was done
        # survives a wrong-tooth undo until it is completed again.
        entry.completed_at = timezone.now()
        # The day the guard keys on: the visit's own day when there is one, so the calendar path
        # and the patient-file path land on the same day for the same visit.
        entry.completed_on = (
            entry.appointment.start.astimezone(CAIRO).date()
            if entry.appointment_id is not None and entry.appointment is not None
            else today_cairo()
        )
        # Same lock as a creation: the duplicate check and the write happen inside it.
        Patient.objects.select_for_update().get(pk=entry.patient_id)
        _refuse_double_completion(entry)
    entry.status = status
    entry.updated_by = user
    from django.db import IntegrityError
    from django.db import transaction as db_transaction

    try:
        with db_transaction.atomic():
            entry.save(
                update_fields=[
                    "status",
                    "completed_on",
                    "completed_at",
                    "updated_by",
                    "updated_at",
                ]
            )
    except IntegrityError as exc:
        if "one_live_completion" in str(exc):
            raise _duplicate_completion() from exc
        raise
    if status == ProcedureStatus.COMPLETED:
        # Only Completed carries money (rule 27): completed outside is recorded, not billed.
        _freeze_price(entry, user)
        _bill_the_completion(entry, user)
    record_audit(
        action="chart.entry.status",
        actor=user,
        branch=entry.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        before={"status": before},
        after={"status": status},
        reason=note,
        ip=ip,
    )
    return entry


@transaction.atomic
def delete_entry(
    *, user: User, entry: ToothEntry, reason: str = "", ip: str | None = None
) -> ToothEntry:
    """Take a recorded procedure off the chart.

    A soft delete, never a row disappearing: the entry leaves the chart and the statement, and the
    audit row keeps who deleted it, when, why, and what its status and money were (Youssef, 8 Dec).
    The refusals are the ones the money already has - company money on the procedure, an approval
    the company has not answered yet, and an issued or paid invoice - because deleting any of them
    would leave the payer holding a document for a procedure that no longer exists, or a claim line
    pointing at a row that does not stand.
    """
    if not (
        user.has_permission_code(P.CHART_UNCOMPLETE) or user.has_permission_code(P.CHART_COMPLETE)
    ):
        raise PermissionDeniedForRole(
            "Deleting a procedure needs chart.uncomplete or chart.complete."
        )
    text = _delete_reason(reason)
    # Read before anything moves (reviewer, 8 Dec): the log says what the row WAS, not what the
    # reversal left behind. On a company-money row the undo runs first, so a snapshot taken after it
    # would say planned with no money and lose the very thing the row is kept for. The money the
    # reversal moved is on the reversal's own rows.
    before = {
        "status": entry.status,
        "tooth": entry.tooth,
        "procedure": entry.procedure_type.name_ar,
        "gross_pt": entry.gross_pt,
        "company_share_pt": entry.company_share_pt,
        "patient_share_pt": entry.patient_share_pt,
    }
    if _carries_company_money(entry):
        # The reversal first, then the row leaves (Youssef, 07:53): a live claim line must never
        # outlive the entry it points at.
        _undo_company_money(user=user, entry=entry, reason=text, ip=ip)
        entry.refresh_from_db()
    from apps.insurance.models import ApprovalRequest, ApprovalStatus

    if ApprovalRequest.objects.filter(
        entry=entry, status=ApprovalStatus.REQUESTED, is_deleted=False
    ).exists():
        raise InvariantViolation(
            "الإجراء مستني موافقة الشركة. الغِ الطلب الأول وبعدها امسحه.",
            code="approval_pending",
        )
    if entry.invoice_line_id is not None:
        from apps.billing.services.completed import release_completion_line

        # The same release the revert does: a draft that nothing is paid on lets the line go, an
        # issued or paid one refuses and says so. A completion issues its own bill, so a freshly
        # completed row has no line and a draft line is released; on an issued bill this button
        # stops and the desk is sent to voiding the invoice or to the undo request, and it takes
        # neither route itself.
        if not release_completion_line(entry, actor=user, ip=ip):
            raise InvariantViolation(
                "This procedure is on an invoice. Void the invoice first.",
                code="entry_invoiced",
            )
        entry.refresh_from_db()
    entry.updated_by = user
    entry.deleted_by = user
    entry.delete()
    record_audit(
        action="chart.entry.delete",
        actor=user,
        branch=entry.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        before=before,
        reason=text,
        ip=ip,
    )
    return entry


@transaction.atomic
def set_tooth_condition(
    *,
    user: User,
    patient: Patient,
    dentition: str,
    tooth: str,
    condition: str,
    ip: str | None = None,
) -> ToothConditionRow | None:
    """Set the tooth's own state. An empty condition clears it (soft delete)."""
    check_tooth(dentition, tooth)
    if condition and condition not in ToothCondition.values:
        raise ValidationFailed("Unknown tooth condition.", code="bad_condition")
    existing = ToothConditionRow.objects.filter(patient=patient, tooth=tooth).first()
    if not condition:
        if existing is not None:
            existing.updated_by = user
            existing.delete()
            record_audit(
                action="chart.tooth.clear",
                actor=user,
                branch=patient.branch,
                object_type="chart.ToothConditionRow",
                object_id=existing.pk,
                before={"condition": existing.condition},
                ip=ip,
            )
        return None
    if existing is None:
        row = ToothConditionRow.objects.create(
            patient=patient,
            branch_id=patient.branch_id,
            dentition=dentition,
            tooth=tooth,
            condition=condition,
            created_by=user,
            updated_by=user,
        )
        before = None
    else:
        row, before = existing, existing.condition
        if before != condition:
            row.condition = condition
            row.dentition = dentition
            row.updated_by = user
            row.save(update_fields=["condition", "dentition", "updated_by", "updated_at"])
    record_audit(
        action="chart.tooth.set",
        actor=user,
        branch=patient.branch,
        object_type="chart.ToothConditionRow",
        object_id=row.pk,
        before={"condition": before} if before else None,
        after={"condition": condition},
        ip=ip,
    )
    return row


def _refuse_double_completion(entry: ToothEntry) -> None:
    """The same tooth cannot be completed twice for the same procedure and charged twice.

    A double submit in the chair is a second click, not a second filling: it refuses with a clear
    conflict instead of making a second charge. An undone completion is not in the way, and a
    voided invoice is not either.
    """
    from django.db.models import Q

    from apps.billing.models import InvoiceStatus

    # The visit is the Cairo day, not the appointment: the calendar path and the patient-file path
    # reach the same tooth on the same day, and one of them carries a visit while the other does
    # not. Keying on the appointment let both through (reviewer, 5 Dec: tooth 31 completed twice,
    # four parallel mixed calls on tooth 33 made two).
    #
    # Both days count, because a completion can be stamped with a visit that is not today: a visit
    # from 90 days ago completed this morning carries the old day, and a visit dated tomorrow
    # carries tomorrow. So another completion is in the way when it carries the same stamped day,
    # or when it was completed today whatever day it carries (reviewer, 5 Dec).
    day_start = datetime.combine(today_cairo(), time.min, tzinfo=CAIRO)
    completed_today = Q(completed_at__gte=day_start, completed_at__lt=day_start + timedelta(days=1))
    same_day = Q(completed_on=entry.completed_on) if entry.completed_on else Q(pk__in=[])
    twice = (
        ToothEntry.objects.filter(
            patient_id=entry.patient_id,
            dentition=entry.dentition,
            tooth=entry.tooth,
            procedure_type_id=entry.procedure_type_id,
            status=ProcedureStatus.COMPLETED,
            is_deleted=False,
        )
        .filter(same_day | completed_today)
        .exclude(pk=entry.pk)
        .exclude(invoice_line__invoice__status=InvoiceStatus.VOID)
        .exists()
    )
    if twice:
        raise _duplicate_completion()


@transaction.atomic
def _bill_the_completion(entry: ToothEntry, user: User) -> None:
    """The charge lands on the patient's open draft the moment the price is frozen.

    Youssef, 5 Dec: nobody should have to remember to bill a procedure. This is the system's own
    act - the doctor gains no billing right and never issues - so a failure here must never fail
    the completion: the money stays in the patient's balance (MONEY-RULES 32) and the reports
    band counts it as completed work with no issued invoice behind it.
    """
    from apps.billing.services.completed import attach_completed_entry
    from apps.core.errors import DomainError

    try:
        attach_completed_entry(entry, actor=user)
    except DomainError as exc:
        # The charge did not land. No billing message goes in front of the doctor, but the fact
        # must be traceable: an audit row says what was held back and why (Main, 5 Dec).
        record_audit(
            action="invoice.charge_held",
            actor=user,
            branch=entry.branch,
            object_type="chart.ToothEntry",
            object_id=entry.pk,
            after={"code": getattr(exc, "code", ""), "reason": str(exc)[:200]},
        )
        return


def _freeze_price(entry: ToothEntry, user: User) -> None:
    """MONEY-RULES 28: the price and both shares are frozen when the doctor completes it.

    The gross is the center price for a percent company and the company's own listed price for a
    price-list company. The company carries its coverage of that gross and the patient the rest:
    a percent company's coverage is its own percent, a price-list company's is the card's coverage
    (100% unless the card says less), and a cash patient is covered by nobody.
    """
    if entry.gross_pt is not None:
        return  # already frozen: a second completion never re-prices a procedure
    procedure = entry.procedure_type.billing_procedure
    if procedure is None:
        raise ValidationFailed(
            "This procedure type has no priced procedure linked to it yet.",
            code="type_not_priced",
        )
    patient = entry.patient
    company = patient.company if patient.payer_type == "corporate" else None
    # The price is worked out on the doctor's grade and the profit lands with that doctor
    # (Youssef, 07:53): the completing person's grade when that person is a billing doctor,
    # otherwise the grade of the doctor already recorded on the entry. Neither side holding a grade
    # is not a price of zero, it is a row nobody has named a doctor for, so it refuses.
    grade = _grade_for(entry, user)
    if grade is None:
        raise InvariantViolation(
            "حدد الدكتور المعالج الأول، عشان السعر يتحسب على درجته.", code="doctor_required"
        )
    # MONEY-RULES 27: a procedure with no doctor yet belongs to whoever completes it, when that
    # person is a billing doctor. A doctor already recorded is never overwritten.
    if entry.doctor_id is None:
        entry.doctor = _treating_doctor(user)
    today = timezone.localdate()
    company_percent = None
    coverage = None
    if company is not None and company.kind == CompanyKind.PERCENT:
        row = price_for(procedure, entry.branch_id, grade, today, company=None)
        company_percent = company.share_percent_bp or 0
        coverage = company_percent
        source = PriceSource.CASH
    elif company is not None:
        row = price_for(procedure, entry.branch_id, grade, today, company=company)
        coverage = patient.coverage_percent_bp  # 100% unless the card says less (rule 33)
        source = PriceSource.COMPANY
    else:
        row = price_for(procedure, entry.branch_id, grade, today, company=None)
        source = PriceSource.CASH
    if company is not None:
        # The company's answer wins over the card: a rejection leaves the patient the whole gross.
        from apps.insurance.services.approvals import coverage_from_approval

        coverage = coverage_from_approval(entry, coverage or 0)
    from apps.insurance.services.approvals import company_share_from_approval, total_override_for

    gross = row.amount_pt
    # A one-off total the reviewer set for this procedure prices this instance only (Youssef,
    # 7 Dec). The settings price is untouched: the row above is still the list's, and the next
    # procedure of the same kind comes in at the book price as usual.
    override = total_override_for(entry)
    if override is not None:
        gross = override
    if company is None:
        company_share = 0
    else:
        company_share = company_share_from_approval(entry, gross, coverage or 0)
        # The percent kept on the entry is the share as it landed, not a second decision.
        coverage = company_share * 10_000 // gross if gross else 0
    patient_share = gross - company_share
    entry.gross_pt = gross
    entry.discount_pt = 0
    entry.coverage_percent_bp = coverage
    entry.company_share_percent_bp = company_percent
    entry.company_share_pt = company_share
    entry.patient_share_pt = patient_share
    entry.price_source = source
    entry.priced_at = timezone.now()
    entry.price = row
    entry.completed_by = user
    entry.save(
        update_fields=[
            "completed_by",
            "doctor",
            "gross_pt",
            "discount_pt",
            "coverage_percent_bp",
            "company_share_percent_bp",
            "company_share_pt",
            "patient_share_pt",
            "price_source",
            "price",
            "priced_at",
            "updated_at",
        ]
    )
    record_audit(
        action="chart.entry.price",
        actor=user,
        branch=entry.branch,
        object_type="chart.ToothEntry",
        object_id=entry.pk,
        after={
            "gross_pt": gross,
            "company_share_pt": company_share,
            "patient_share_pt": patient_share,
            "coverage_percent_bp": coverage,
            "company_share_percent_bp": company_percent,
            "price_source": source,
        },
    )


def _require_doctor(user: User) -> None:
    """Spec 04: writing the treatment plan is a permission, held by the doctor role by default."""
    if not user.has_permission_code(P.PLANS_WRITE):
        raise PermissionDeniedForRole("Only the doctor writes a treatment plan.")


def create_plan(
    *, user: User, patient: Patient, title: str, note: str = "", ip: str | None = None
) -> TreatmentPlan:
    _require_doctor(user)
    plan = TreatmentPlan.objects.create(
        patient=patient,
        branch_id=patient.branch_id,
        title=title[:120],
        note=note[:300],
        doctor=_treating_doctor(user),
        created_by=user,
        updated_by=user,
    )
    record_audit(
        action="chart.plan.create",
        actor=user,
        branch=patient.branch,
        object_type="chart.TreatmentPlan",
        object_id=plan.pk,
        after={"patient": patient.pk, "title": plan.title},
        ip=ip,
    )
    return plan


@transaction.atomic
def accept_plan(*, user: User, plan: TreatmentPlan, ip: str | None = None) -> TreatmentPlan:
    """Reception records the patient's consent. One plan is accepted; the others are superseded."""
    # Lock the patient's plans first: two receptionists accepting at once must not leave two
    # accepted plans (the partial unique index is the backstop).
    list(
        TreatmentPlan.objects.select_for_update().filter(patient_id=plan.patient_id).order_by("pk")
    )
    plan = TreatmentPlan.objects.get(pk=plan.pk)
    if plan.status != PlanStatus.PROPOSED:
        raise ValidationFailed("Only a proposed plan can be accepted.", code="plan_not_proposed")
    others = TreatmentPlan.objects.filter(
        patient_id=plan.patient_id, status=PlanStatus.ACCEPTED
    ).exclude(pk=plan.pk)
    for other in others:
        other.status = PlanStatus.SUPERSEDED
        other.updated_by = user
        other.save(update_fields=["status", "updated_by", "updated_at"])
        record_audit(
            action="chart.plan.supersede",
            actor=user,
            branch=other.branch,
            object_type="chart.TreatmentPlan",
            object_id=other.pk,
            before={"status": PlanStatus.ACCEPTED},
            after={"status": PlanStatus.SUPERSEDED},
            ip=ip,
        )
    plan.status = PlanStatus.ACCEPTED
    plan.accepted_at = timezone.now()
    plan.accepted_by = user
    plan.updated_by = user
    plan.save(update_fields=["status", "accepted_at", "accepted_by", "updated_by", "updated_at"])
    record_audit(
        action="chart.plan.accept",
        actor=user,
        branch=plan.branch,
        object_type="chart.TreatmentPlan",
        object_id=plan.pk,
        after={"status": PlanStatus.ACCEPTED, "accepted_by": user.pk},
        ip=ip,
    )
    return plan


def _undo_reason(reason: str | None) -> str:
    text = (reason or "").strip()
    if not text:
        raise ValidationFailed("اكتب سبب التراجع.", code="undo_reason_required")
    if len(text) > 300:
        raise ValidationFailed("السبب أطول من ٣٠٠ حرف.", code="undo_reason_too_long")
    return text


def _delete_reason(reason: str | None) -> str:
    """A soft delete leaves a line in the change log, and a line with no reason is one nobody can
    act on later - the one row that cannot explain itself (reviewer, 8 Dec)."""
    text = (reason or "").strip()
    if not text:
        raise ValidationFailed("اكتب سبب مسح الإجراء.", code="delete_reason_required")
    if len(text) > 300:
        raise ValidationFailed("السبب أطول من ٣٠٠ حرف.", code="delete_reason_too_long")
    return text


def _carries_company_money(entry: ToothEntry) -> bool:
    """Is a third party's money on this procedure (Youssef, 07:53)?

    A company share, an adjustment row beside the freeze, or a live line on a month's claim. Any of
    the three means the payer is part of this procedure's money, and the row's own exits are not
    allowed to move it.
    """
    from apps.insurance.models import ClaimLine

    return (
        entry.company_share_pt > 0
        or entry.adjustments.exists()
        or ClaimLine.objects.filter(entry=entry, is_deleted=False).exists()
    )


def _company_money_refusal(user: User) -> str:
    """What this role can actually do about a row that carries company money (Youssef, 8 Dec).

    The old line told everyone to file an undo request or use the companies screen. The accountant
    holds neither chart.undo_request nor approvals.decide, so that sent him to a button that is not
    on his screen; the branch manager and the doctor do hold the request. Each role reads the route
    it has, and a role with none is told who the revert needs instead of being invited to file
    something it cannot.
    """
    if user.has_permission_code(P.CHART_UNDO_REQUEST):
        return (
            "الإجراء عليه حصة شركة. ابعت طلب تراجع عن الإكمال، والطلب بيتعتمد من اللي معاه اعتماد "
            "التراجع."
        )
    return "الإجراء عليه حصة شركة. مش من صلاحيتك ترجعه: التراجع محتاج مالك المركز أو مراجع الشركات."


def _company_money_request_refusal() -> str:
    """What the request door says on a row that carries company money (reviewer, 8 Dec).

    The direct-door line tells the reader to file an undo request. On the request door that is the
    thing they just tried, and it cannot be done from there at all: the request is refused before a
    row is written, and the roles that could file one hold approvals.decide, which never see this
    line. So the request door says where the undo actually happens - the company reviewer's
    approval, from the procedure's own row - instead of naming a request that cannot exist.
    """
    return (
        "الإجراء عليه حصة شركة. مش هينفع تطلب تراجعه من هنا: التراجع بيتعمل بواسطة مراجع "
        "الشركات (اعتماد الشركات) من سطر الإجراء نفسه."
    )


def _undo_company_money(
    *, user: User, entry: ToothEntry, reason: str | None, ip: str | None = None
) -> UndoRequest:
    """Company money leaves the row the way the undo path leaves it, or not at all (rule 37).

    Youssef, 07:53: if the owner is the one deleting, the undo is made at once with nobody's
    acceptance, because he is the highest role. So an actor holding `chart.undo_direct` - the owner
    and the company reviewer - runs the undo in this same click: the request is created, audited and
    applied, the reversal line is written, the freeze moves onto it and `sync_line` follows the
    entry. Everyone else is refused and told to take the undo request, because a branch manager or
    an accountant moving a company's money is not this button's business.
    """
    if not user.has_permission_code(P.CHART_UNDO_DIRECT):
        raise InvariantViolation(_company_money_refusal(user), code="entry_company_share")
    return _create_undo(user=user, entry=entry, reason=reason, ip=ip)


def _refuse_company_money(entry: ToothEntry, user: User, *, door: str = "direct") -> None:
    """A third party's money is never moved by a doctor's undo (MONEY-RULES 37).

    A company share, an adjustment row beside the freeze, or a line on a month's claim all mean
    the company is part of this procedure's money, so the undo stops here and each door gets the
    line that is true where it is read: the direct and delete doors name the undo request, the
    request door says the undo happens by the company reviewer's approval, from the row itself.
    A rejected approval is not this: its share is zero and the patient carries the gross, so the
    undo may proceed and the approval stays answered.

    The company reviewer owns the company's money side (Youssef, 7 Dec): with approvals.decide a
    share or an adjustment row does not stop him - the reversal takes the share to zero and
    sync_line follows the entry. A line on a batch that has already gone to the company is the one
    thing he cannot move from here, and that is _refuse_sent_claim.
    """
    if user.has_permission_code(P.APPROVALS_DECIDE):
        return
    if entry.company_share_pt > 0 or entry.adjustments.exists():
        line = (
            _company_money_request_refusal() if door == "request" else _company_money_refusal(user)
        )
        raise InvariantViolation(line, code="entry_company_share")


def _two_months_after(day: date) -> date:
    """The same day two calendar months later, clamped to the month's length."""
    month = day.month + 2
    year = day.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _is_owner(user: User) -> bool:
    return user.role_id is not None and user.role.code == RoleCode.OWNER.value


def _refuse_too_old(user: User, entry: ToothEntry) -> None:
    """Past two calendar months a reversal is the owner's alone (Youssef, 7 Dec).

    By then the month's claim has been built, sent and answered, and reversing a line is a books
    correction rather than a clinical one. Two calendar months, not sixty days: the boundary is a
    date a person reads off the calendar, and it is the completed date that starts it.
    """
    if _is_owner(user):
        return
    done = entry.completed_at
    if done is None:
        return
    if timezone.is_aware(done):
        done = timezone.localtime(done)
    if today_cairo() > _two_months_after(done.date()):
        raise InvariantViolation(
            "الإجراء ده مكتمل من أكتر من شهرين، والتراجع عنه للمالك بس.",
            code="undo_too_old",
        )


def _refuse_sent_claim(user: User, entry: ToothEntry) -> None:
    """A line the payer has already been asked for is not reversed from the chart (Youssef, 7 Dec).

    An open month's batch follows the entry: sync_line rewrites the line or drops it when the share
    goes to zero. A batch that has been sent or answered is the company's paper, and changing a
    month the company already holds is a correction, not an undo. The owner makes it.
    """
    from apps.insurance.models import ClaimBatchStatus, ClaimLine

    if _is_owner(user):
        return
    line = ClaimLine.objects.filter(entry=entry).select_related("batch").first()
    if line is not None and line.batch.status != ClaimBatchStatus.OPEN:
        raise InvariantViolation(
            "الإجراء ده في مطالبة اترسلت خلاص، والتراجع عنه من شاشة الشركات.",
            code="entry_on_sent_claim",
        )


@transaction.atomic
def request_undo(
    *, user: User, entry: ToothEntry, reason: str | None, ip: str | None = None
) -> UndoRequest:
    """Ask to take a completed procedure off the account (MONEY-RULES 37, spec 04)."""
    if not user.has_permission_code(P.CHART_UNDO_REQUEST):
        raise PermissionDeniedForRole("مش من صلاحياتك تطلب تراجع عن إكمال.")
    return _create_undo(user=user, entry=entry, reason=reason, ip=ip, door="request")


@transaction.atomic
def _create_undo(
    *,
    user: User,
    entry: ToothEntry,
    reason: str | None,
    ip: str | None = None,
    door: str = "direct",
) -> UndoRequest:
    """The undo itself: one row, a reason, audited, and applied at once when it may be.

    `request_undo` is this behind the chart.undo_request gate. The two exits on the row are this
    without it: an owner or a company reviewer taking a company-money procedure off does not ask
    himself for permission, he makes the reversal and the row follows (Youssef, 07:53).
    """
    text = _undo_reason(reason)
    if entry.status != ProcedureStatus.COMPLETED:
        raise InvariantViolation("الإجراء مش مكتمل.", code="entry_not_completed")
    _refuse_company_money(entry, user, door=door)
    _refuse_too_old(user, entry)
    _refuse_sent_claim(user, entry)
    if UndoRequest.objects.filter(entry=entry, status=UndoStatus.REQUESTED).exists():
        raise InvariantViolation("فيه طلب تراجع مفتوح للإجراء ده.", code="undo_open")
    direct = user.has_permission_code(P.CHART_UNDO_DIRECT)
    row = UndoRequest.objects.create(
        branch=entry.branch,
        entry=entry,
        reason=text,
        requested_by=user,
        direct=direct,
        created_by=user,
    )
    record_audit(
        action="chart.undo.request",
        actor=user,
        branch=entry.branch,
        object_type="chart.UndoRequest",
        object_id=row.pk,
        after={"entry": entry.pk, "reason": text, "direct": direct},
        ip=ip,
    )
    if direct:
        # chart.undo_direct: no request behind it, still a reason, still audited, still alerted.
        apply_undo(user=user, undo=row, ip=ip)
    else:
        _notify_undo_requested(row)
    return row


def _owners():
    return list(User.objects.filter(is_active=True, role__code=RoleCode.OWNER.value))


def _notify_undo_requested(row: UndoRequest) -> None:
    """The people who must answer hear at once (spec 03)."""
    entry = row.entry
    if row.requested_by.has_permission_code(P.CHART_COMPLETE):
        deciders = holders_of(P.CHART_UNDO_APPROVE, entry.branch)
    else:
        completer = entry.completed_by or entry.doctor
        if completer is not None and completer.is_active:
            deciders = [completer, *_owners()]
        else:
            deciders = holders_of(P.CHART_UNDO_CONFIRM, entry.branch)
    notify(
        users=[u for u in deciders if u.pk != row.requested_by_id],
        kind="undo_requested",
        title_ar="طلب تراجع عن إجراء مكتمل",
        body_ar=(
            f"{row.requested_by.full_name} طلب التراجع عن {entry.procedure_type.name_ar} "
            f"للمريض {entry.patient.full_name}. السبب: {row.reason}"
        ),
        object_type="chart.UndoRequest",
        object_id=row.pk,
        branch=row.branch,
    )


def expected_decider(undo: UndoRequest) -> User | None:
    """The one name the waiting line gives (spec 04): who this request waits on.

    A clinician's request is the money call: the branch manager, else the owner. A reception
    request is the clinical fact: the completing doctor. When that doctor is inactive or gone,
    no single name fits - any doctor of the branch and the owner can answer - so None and the
    caller words it.
    """
    if undo.requested_by.has_permission_code(P.CHART_COMPLETE):
        manager = (
            User.objects.filter(
                is_active=True,
                role__code=RoleCode.BRANCH_MANAGER.value,
                branches=undo.branch,
            )
            .order_by("pk")
            .first()
        )
        if manager is not None:
            return manager
        return (
            User.objects.filter(is_active=True, role__code=RoleCode.OWNER.value)
            .order_by("pk")
            .first()
        )
    completer = undo.entry.completed_by or undo.entry.doctor
    if completer is not None and completer.is_active:
        return completer
    return None


def _decider_error(user: User, undo: UndoRequest) -> str | None:
    """None when this user may decide the request; an Arabic line naming who it goes to otherwise.

    The requester never decides their own request. A clinician's request (the requester holds
    chart.complete) is the money call: chart.undo_approve, the branch manager or the owner. A
    reception request is the clinical fact (spec 03: the doctor accepts or rejects): the
    completing doctor, and when that doctor is inactive or gone any doctor of the branch, and the
    owner always - so a reception request can never deadlock.
    """
    if user.pk == undo.requested_by_id:
        return "مينفعش ترد على طلبك بنفسك."
    if undo.requested_by.has_permission_code(P.CHART_COMPLETE):
        if not user.has_permission_code(P.CHART_UNDO_APPROVE):
            return "طلب الدكتور بيعتمده مدير الفرع أو المالك."
        return None
    if user.role.code == RoleCode.OWNER.value:
        return None
    completer = undo.entry.completed_by or undo.entry.doctor
    if completer is not None and completer.is_active:
        if user.pk == completer.pk:
            return None
        return "الطلب ده بيأكده الدكتور اللي عمل الإجراء."
    in_branch = user.role.all_branches or user.branches.filter(pk=undo.branch_id).exists()
    if in_branch and user.has_permission_code(P.CHART_UNDO_CONFIRM):
        return None
    return "الدكتور اللي عمل الإجراء مش موجود؛ أي دكتور في الفرع يقدر يأكد."


@transaction.atomic
def decide_undo(
    *, user: User, undo: UndoRequest, approve: bool, note: str | None, ip: str | None = None
) -> UndoRequest:
    """Answer an undo request. Approving applies it in the same transaction."""
    if undo.status != UndoStatus.REQUESTED:
        raise InvariantViolation("طلب التراجع ده اتقفل خلاص.", code="undo_not_requested")
    message = _decider_error(user, undo)
    if message is not None:
        raise PermissionDeniedForRole(message)
    text = (note or "").strip()
    if not approve and not text:
        raise ValidationFailed("اكتب سبب الرفض.", code="undo_decision_note_required")
    if len(text) > 300:
        raise ValidationFailed("سبب الرفض أطول من ٣٠٠ حرف.", code="undo_decision_note_too_long")
    undo.decision_note = text
    if approve:
        apply_undo(user=user, undo=undo, ip=ip)
        _notify_undo_decided(undo, approved=True)
        return undo
    undo.status = UndoStatus.REFUSED
    undo.decided_by = user
    undo.decided_at = timezone.now()
    undo.updated_by = user
    undo.save()
    record_audit(
        action="chart.undo.decide",
        actor=user,
        branch=undo.branch,
        object_type="chart.UndoRequest",
        object_id=undo.pk,
        before={"status": "requested"},
        after={"status": "refused", "decision_note": text},
        ip=ip,
    )
    _notify_undo_decided(undo, approved=False)
    return undo


def _notify_undo_decided(row: UndoRequest, *, approved: bool) -> None:
    """The requester hears the accept or the reject (spec 03)."""
    if row.decided_by_id == row.requested_by_id:
        return  # a direct undo: the actor already knows
    notify(
        users=[row.requested_by],
        kind="undo_decided",
        title_ar="اتقبل طلب التراجع" if approved else "اترفض طلب التراجع",
        body_ar=(
            f"{row.decided_by.full_name} "
            + ("وافق" if approved else "رفض")
            + (f". {row.decision_note}" if row.decision_note else "")
        ),
        object_type="chart.UndoRequest",
        object_id=row.pk,
        branch=row.branch,
    )


@transaction.atomic
def cancel_undo(*, user: User, undo: UndoRequest, ip: str | None = None) -> UndoRequest:
    """The requester takes their own request back before anyone answers it."""
    if undo.status != UndoStatus.REQUESTED:
        raise InvariantViolation("طلب التراجع ده اتقفل خلاص.", code="undo_not_requested")
    if undo.requested_by_id != user.pk:
        raise PermissionDeniedForRole("اللي طلب التراجع بس هو اللي يقدر يلغيه.")
    undo.status = UndoStatus.CANCELLED
    undo.updated_by = user
    undo.save()
    record_audit(
        action="chart.undo.cancel",
        actor=user,
        branch=undo.branch,
        object_type="chart.UndoRequest",
        object_id=undo.pk,
        before={"status": "requested"},
        after={"status": "cancelled"},
        ip=ip,
    )
    return undo


@transaction.atomic
def apply_undo(*, user: User, undo: UndoRequest, ip: str | None = None) -> UndoRequest:
    """The money move behind an approved undo (MONEY-RULES 37).

    The decision and the application commit together, so an approved request is always an applied
    one. Who may call this is the decide endpoint's business; this service owns the invariants.

    A completed entry does not always sit on an invoice: completing freezes the price, and the
    invoice is made from entries later (rule 30). An unbilled entry therefore leaves no reversal
    line and no credit, and needs no shift: the most common undo is a wrong tooth on work that was
    never billed, and a purely clinical correction should not send the doctor to open a shift
    first. An undo that moves money - one on an issued bill that took payments or deposits - needs
    a drawer to record it on; an issued bill that took nothing does not.
    """
    from apps.billing.models import (
        Invoice,
        InvoiceLine,
        InvoiceStatus,
        LineKind,
        PatientCredit,
        Shift,
    )
    from apps.billing.services.common import lock_shifts, net_paid, open_shift_of, paid_toward
    from apps.billing.services.invoices import apply_totals, totals_from_lines

    if undo.status != UndoStatus.REQUESTED:
        raise InvariantViolation("طلب التراجع ده اتقفل خلاص.", code="undo_not_requested")
    entry = ToothEntry.objects.select_for_update().get(pk=undo.entry_id)
    if entry.status != ProcedureStatus.COMPLETED:
        raise InvariantViolation("الإجراء مش مكتمل.", code="entry_not_completed")
    _refuse_company_money(entry, user)
    _refuse_too_old(user, entry)
    _refuse_sent_claim(user, entry)
    line = entry.invoice_line
    if line is not None:
        # The pointer must name a live line of its invoice: a draft edit rewrites the draft's
        # lines, and trusting a deleted row would price the reversal from history and judge the
        # discount guard against a line that is gone.
        line = InvoiceLine.objects.filter(pk=line.pk, invoice_id=line.invoice_id).first()
        if line is None:
            raise InvariantViolation(
                "سطر الإجراء على الفاتورة اتغير، والتراجع هنا لازم يتعمل من الإدارة.",
                code="entry_invoice_line_stale",
            )
    reversal = None
    credit = None
    invoice_before = None
    invoice_after = None
    if line is not None:
        invoice_before = {"gross_pt": line.invoice.gross_pt, "total_pt": line.invoice.total_pt}
        amount = line.total_pt
        if line.invoice.status == InvoiceStatus.DRAFT:
            inv = Invoice.objects.select_for_update(of=("self",)).get(pk=line.invoice_id)
            # A draft is editable (rule 8): the line leaves it and the draft is recomputed
            # from its live lines, like every other line write.
            line.delete()  # soft: the draft keeps its history
            apply_totals(inv, totals_from_lines(inv))
            inv.updated_by = user
            inv.save()
            if not InvoiceLine.objects.filter(invoice=inv, is_deleted=False).exists():
                # An emptied draft has nothing to issue and nothing to bill, and would only block
                # the shift close: discard it (reviewer, 5 Dec).
                from apps.billing.services.invoices import delete_draft

                delete_draft(user=user, invoice_id=inv.pk, ip=ip)
                invoice_after = {"gross_pt": 0, "total_pt": 0}
        else:
            # The reversal and the credit land on the actor's own open shift when they have one -
            # a cashier undoing their own work stays on their own drawer - and otherwise on the
            # branch's currently open shift, most recently opened, so a doctor who runs no drawer
            # can still answer the reception request the screen names his. Lock order everywhere
            # in billing: shifts by id, then the invoice (common.py).
            shift = open_shift_of(user, undo.branch_id)
            if shift is None:
                shift = (
                    Shift.objects.filter(branch_id=undo.branch_id, closed_at__isnull=True)
                    .order_by("-opened_at", "-pk")
                    .first()
                )
            lock_shifts(
                user,
                {s for s in (shift.pk if shift else None, line.invoice.shift_id) if s is not None},
            )
            inv = Invoice.objects.select_for_update(of=("self",)).get(pk=line.invoice_id)
            invoice_before = {"gross_pt": inv.gross_pt, "total_pt": inv.total_pt}
            # Rule 37 needs a drawer only for an undo that gives money back, and what a bill took
            # is its payments and its applied deposits, never its total: a bill with nothing paid
            # on it has nothing to hand back, so reversing its charge moves no cash and must not
            # send the doctor hunting for an open drawer at night (parent, 7 Dec). Read after the
            # invoice lock, so a payment landing at the same moment cannot slip past the check.
            if shift is None and paid_toward(inv.pk) > 0:
                raise InvariantViolation(
                    "مفيش شفت مفتوح في الفرع عشان التراجع يتسجل.", code="no_open_shift"
                )
            top = max([x.position for x in InvoiceLine.all_objects.filter(invoice=inv)] + [0])
            reversal = InvoiceLine.objects.create(
                invoice=inv,
                position=top + 1,
                procedure=line.procedure,
                name_ar=line.name_ar,
                tooth=line.tooth,
                doctor=line.doctor,
                price=line.price,
                quantity=1,
                unit_price_pt=line.unit_price_pt,
                discount_pt=0,
                discount_reason="",
                total_pt=amount,
                kind=LineKind.REVERSAL,
                reversal_of=line,
                reversal_shift=shift,
                created_by=user,
            )
            # The invoice is re-read off its lines, never decremented: the reversal cancels the
            # charge, the charge's line discount goes with it, and الخصم only counts discounts
            # on charges that still stand. The reversal is already in the lines this reads.
            totals = totals_from_lines(inv)
            if totals["total_pt"] < 0:
                # Rule 3 (the discount is at most what the lines leave) would break: an
                # invoice-level discount over procedures that are then undone. The transaction
                # rolls back, so nothing is written.
                raise InvariantViolation(
                    "الفاتورة عليها خصم على الإجمالي، والتراجع هنا لازم يتعمل من الإدارة.",
                    code="invoice_discount_blocks_undo",
                )
            apply_totals(inv, totals)
            inv.updated_by = user
            inv.save()
            # Each source goes back where it came from (parent, 7 Dec): the deposits this bill
            # took are released, so the advance's remainder goes back up and the next bill takes
            # it again automatically, while cash actually handed over becomes a credit. A mixed
            # bill splits into both, and the two add up to what was paid.
            from apps.billing.services.advances import release_advances

            release_advances(inv.pk)
            from apps.billing.services.credits import release_credits

            release_credits(inv.pk)
            cash_received = net_paid(inv.pk)
            if cash_received > inv.total_pt:
                # Rule 11 holds at every instant: the excess is a credit the clinic holds for
                # the patient, written in the same transaction. It is not a refund (rule 14).
                credit = PatientCredit.objects.create(
                    branch=inv.branch,
                    patient=inv.patient,
                    invoice=inv,
                    amount_pt=cash_received - inv.total_pt,
                    reason=undo.reason,
                    shift=shift,
                    undo_request=undo,
                    created_by=user,
                )
        invoice_after = {"gross_pt": inv.gross_pt, "total_pt": inv.total_pt}
    now = timezone.now()
    # The freeze leaves the entry and survives, column for column, on the undo row (rule 28).
    undo.gross_pt = entry.gross_pt
    undo.discount_pt = entry.discount_pt
    undo.patient_share_pt = entry.patient_share_pt
    undo.company_share_pt = entry.company_share_pt
    undo.coverage_percent_bp = entry.coverage_percent_bp
    undo.company_share_percent_bp = entry.company_share_percent_bp
    undo.price_source = entry.price_source
    undo.price = entry.price
    undo.invoice_line = line
    undo.completed_by = entry.completed_by
    undo.reversal_line = reversal
    undo.status = UndoStatus.APPROVED
    undo.decided_by = user
    undo.decided_at = now
    undo.applied_at = now
    undo.updated_by = user
    undo.save()
    entry.status = ProcedureStatus.PLANNED
    entry.gross_pt = None
    entry.discount_pt = 0
    entry.coverage_percent_bp = None
    entry.company_share_percent_bp = None
    entry.company_share_pt = 0
    entry.patient_share_pt = 0
    entry.price_source = ""
    entry.price = None
    entry.priced_at = None
    entry.invoice_line = None
    entry.completed_by = None
    entry.updated_by = user
    entry.save()
    # An adjustment row is a later decision sitting beside the freeze (rule 35). Taking the
    # procedure off would leave its money on the company's open claim, so the reversal cancels each
    # live row with its exact opposite in this same transaction: the ledger keeps both rows, and
    # the sums the claim and the patient's balance read come back to zero (reviewer, 7 Dec).
    from apps.insurance.models import (
        ApprovalRequest,
        ClaimBatchStatus,
        ClaimLine,
        EntryAdjustment,
    )
    from apps.insurance.services.claims import sync_line

    live = list(EntryAdjustment.objects.filter(entry=entry, is_deleted=False))
    net_company = sum(row.company_share_delta_pt for row in live)
    net_patient = sum(row.patient_share_delta_pt for row in live)
    net_gross = sum(row.gross_delta_pt for row in live)
    if net_company or net_patient or net_gross:
        # One row cancels the net, not one per row: a second reversal of the same procedure finds
        # the net at zero and writes nothing, instead of piling a mirror on every mirror.
        EntryAdjustment.objects.create(
            entry=entry,
            approval_id=next((row.approval_id for row in reversed(live) if row.approval_id), None),
            company_share_delta_pt=-net_company,
            patient_share_delta_pt=-net_patient,
            gross_delta_pt=-net_gross,
            reason=f"تراجع عن الإجراء: {undo.reason}"[:300],
            applied_by=user,
            created_by=user,
        )
    # The company's paper follows the reversal: an open month's line is rewritten to zero and
    # dropped, and the approval that priced this procedure stops standing as its answer. A reversal
    # that lands after the line already went to the company is marked rather than hidden - the
    # chart and the paper disagree, and the report has to show it (Youssef, 7 Dec).
    sync_line(entry=entry, user=user)
    # A decision that pushed part of this procedure onto the patient's bill is taken back with it:
    # the work came off the chart, so nothing for it may be left owing, and the bill still shows
    # why the charge went away (قرار تنفيذي، 8 Dec).
    from apps.billing.services.completed import reverse_decision_charges

    reverse_decision_charges(
        entry=entry, reason=f"تراجع عن الإجراء: {undo.reason}"[:300], actor=user, ip=ip
    )
    sent = (
        ClaimLine.objects.filter(entry=entry).exclude(batch__status=ClaimBatchStatus.OPEN).exists()
    )
    ApprovalRequest.objects.filter(entry=entry, reversed_at__isnull=True).update(
        reversed_at=now, reversed_by=user, reversed_after_sent=sent
    )
    record_audit(
        action="chart.undo.apply",
        actor=user,
        branch=entry.branch,
        object_type="chart.UndoRequest",
        object_id=undo.pk,
        before={
            "entry_status": "completed",
            "invoice": invoice_before,
        },
        after={
            "entry_status": "planned",
            "invoice": invoice_after,
            "reversal_line": reversal.pk if reversal else None,
            "patient_credit": credit.pk if credit else None,
        },
        ip=ip,
    )
    # A sensitive action (spec 03): the owner hears of every applied undo, direct or approved.
    # The actor is left out - they know what they just did.
    notify(
        users=[u for u in _owners() if u.pk != user.pk],
        kind="undo_applied",
        title_ar="تراجع عن إجراء مكتمل",
        body_ar=(
            f"{user.full_name} رجّع {entry.procedure_type.name_ar} للمريض "
            f"{entry.patient.full_name} إلى مخطط. السبب: {undo.reason}"
        ),
        object_type="chart.UndoRequest",
        object_id=undo.pk,
        branch=entry.branch,
    )
    return undo


@transaction.atomic
def set_type_note(
    *, user: User, type_id: int, xray_note: bool, ip: str | None = None
) -> ProcedureType:
    """Turn the "بحاجة لأشعة" note on or off for one procedure type (Youssef, 7 Dec).

    A setting, edited from the settings screen, and a warning only: nothing here refuses a
    booking, a completion or an invoice, so the note can never take work away from the clinic.
    """
    if not user.has_permission_code(P.PRICING_MANAGE):
        raise PermissionDeniedForRole(
            "تعديل أنواع الإجراءات من إعدادات الأسعار.", code="type_settings_denied"
        )
    row = (
        ProcedureType.objects.select_for_update(of=("self",))
        .filter(pk=type_id, is_deleted=False)
        .first()
    )
    if row is None:
        raise NotFoundInBranch("Not found.")
    before = row.xray_note
    if before != xray_note:
        row.xray_note = xray_note
        row.updated_by = user
        row.save(update_fields=["xray_note", "updated_by", "updated_at"])
        record_audit(
            action=AuditAction.UPDATE,
            actor=user,
            branch=None,
            object_type="chart.ProcedureType",
            object_id=row.pk,
            before={"xray_note": before},
            after={"xray_note": row.xray_note},
            ip=ip,
        )
    return row
