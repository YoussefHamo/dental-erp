"""Billing the completed procedures of a patient (MONEY-RULES 27-31).

The chart is the source of the numbers: an invoice made from completed procedures carries the
patient share frozen on each entry, and an entry is billed at most once. A void or a discarded
draft releases its entries, so they can be billed again on a corrected invoice.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Max, Q, Sum

from apps.billing.models import Invoice, InvoiceLine, InvoiceStatus, LineKind
from apps.billing.services.common import (
    lock_shifts,
    not_found,
    require_open_shift,
    today_cairo,
)
from apps.billing.services.invoices import _check_payer, _snapshot
from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.errors import InvariantViolation, ValidationFailed
from apps.core.models import AuditAction, User
from apps.core.selectors import for_user
from apps.core.services.audit import record_audit
from apps.patients.models import Patient

COMPLETED = (ProcedureStatus.COMPLETED,)  # rule 27: completed outside carries no price


def patient_share_pt(entry: ToothEntry) -> int:
    """What the patient owes on this procedure: the frozen share plus any later adjustment.

    A company's answer that arrives after completion moves the money in an adjustment row beside
    the snapshot (MONEY-RULES 35), so both the balance and the invoice read the sum of the two."""
    delta = entry.adjustments.aggregate(t=Sum("patient_share_delta_pt"))["t"] or 0
    return entry.patient_share_pt + delta


def company_share_pt(entry: ToothEntry) -> int:
    """What the company carries: the frozen share plus any later adjustment (MONEY-RULES 35)."""
    delta = entry.adjustments.aggregate(t=Sum("company_share_delta_pt"))["t"] or 0
    return entry.company_share_pt + delta


def gross_pt(entry: ToothEntry) -> int:
    """The procedure's whole price: the frozen total plus any later decision that edited it.

    A late answer that edits the total moves the price itself (Youssef, 7 Dec), so the figure the
    bill shows is the snapshot plus the adjustments beside it, the same sum the card reads."""
    delta = entry.adjustments.aggregate(t=Sum("gross_delta_pt"))["t"] or 0
    return (entry.gross_pt or 0) + delta


def billable_entries(patient) -> list[ToothEntry]:
    """Completed, priced, patient-billable and not yet on an invoice."""
    return list(
        ToothEntry.objects.filter(
            patient=patient,
            status__in=COMPLETED,
            invoice_line__isnull=True,
        )
        .filter(Q(patient_share_pt__gt=0) | Q(adjustments__isnull=False))
        .distinct()
        .select_related("procedure_type", "price")
        .order_by("pk")
    )


@transaction.atomic
def create_draft_from_entries(
    *, user: User, patient, entry_ids: list[int], notes: str = "", ip: str | None = None
) -> Invoice:
    shift = require_open_shift(user, patient.branch_id)
    locked = lock_shifts(user, {shift.pk}).get(shift.pk)
    if locked is None or locked.closed_at is not None:
        raise InvariantViolation("Open your shift before taking money.", code="no_open_shift")
    _check_payer(patient)
    wanted = list(dict.fromkeys(entry_ids))
    if not wanted:
        raise ValidationFailed("Pick at least one completed procedure.", code="no_entries")
    entries = list(
        ToothEntry.objects.select_for_update(of=("self",))
        .filter(pk__in=wanted, patient=patient, is_deleted=False)
        .order_by("pk")
    )
    if len(entries) != len(wanted):
        raise ValidationFailed(
            "Some of those procedures are not this patient's.", code="bad_entries"
        )
    for entry in entries:
        if entry.status not in COMPLETED:
            raise InvariantViolation(
                "Only a completed procedure is billed.", code="entry_not_completed"
            )
        if entry.invoice_line_id is not None:
            # The refusal names the invoice that already carries it, so the screen can link
            # straight to it instead of leaving the cashier to hunt (Main, 5 Dec).
            raise InvariantViolation(
                "That procedure is already on an invoice.",
                code="entry_already_invoiced",
                details={"invoice": entry.invoice_line.invoice_id, "entry": entry.pk},
            )
        if patient_share_pt(entry) <= 0:
            raise InvariantViolation(
                "That procedure has nothing left for the patient to pay.",
                code="entry_nothing_to_pay",
            )
        if entry.price_id is None or entry.procedure_type.billing_procedure_id is None:
            raise InvariantViolation(
                "That procedure was completed without a price.", code="entry_not_priced"
            )
    # The line carries the doctor who completed it, not whoever recorded the procedure.
    doctor_id = entries[0].completed_by_id or entries[0].doctor_id or user.pk
    inv = Invoice(
        patient=patient,
        payer_type=patient.payer_type,
        company_id=patient.company_id,
        medical_card_number=patient.medical_card_number,
        branch=patient.branch,
        doctor_id=doctor_id,
        shift=shift,
        invoice_date=today_cairo(),
        notes=notes.strip()[:500],
        created_by=user,
        updated_by=user,
    )
    inv.save()
    total = 0
    # A draft made here is new, so its lines start at one: there is nothing to collide with.
    for position, entry in enumerate(entries, start=1):
        procedure = entry.procedure_type.billing_procedure
        share = patient_share_pt(entry)
        line = InvoiceLine.objects.create(
            invoice=inv,
            position=position,
            procedure=procedure,
            name_ar=procedure.name_ar,
            tooth=entry.tooth,
            doctor_id=entry.completed_by_id or entry.doctor_id or user.pk,
            price=entry.price,
            quantity=1,
            unit_price_pt=share,
            discount_pt=0,
            discount_reason="",
            total_pt=share,
            created_by=user,
            updated_by=user,
        )
        entry.invoice_line = line
        entry.updated_by = user
        entry.save(update_fields=["invoice_line", "updated_by", "updated_at"])
        total += share
    inv.gross_pt = total
    inv.discount_pt = 0
    inv.invoice_discount_pt = 0
    inv.total_pt = total
    inv.updated_by = user
    inv.save()
    record_audit(
        action=AuditAction.CREATE,
        actor=user,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        after=_snapshot(inv),
        ip=ip,
    )
    return inv


def release_entries(invoice_id: int) -> None:
    """A voided or discarded invoice frees its procedures to be billed again."""
    for entry in ToothEntry.objects.filter(invoice_line__invoice_id=invoice_id):
        entry.invoice_line = None
        entry.save(update_fields=["invoice_line", "updated_at"])


def release_completion_line(entry: ToothEntry, *, actor: User, ip: str | None = None) -> bool:
    """Take a completed procedure back off its invoice when the invoice has not left the desk.

    A mis-click in the chair is the doctor's to correct: while the draft is unissued and nothing
    has been paid on it, the line leaves, the draft is recounted, and an emptied draft is
    discarded. Once the invoice is issued, the undo-request path stands (MONEY-RULES 37).
    """
    if entry.invoice_line_id is None:
        return True
    line = entry.invoice_line
    invoice = line.invoice
    if invoice.status != InvoiceStatus.DRAFT or invoice.is_deleted:
        return False
    from apps.billing.services.common import paid_toward

    if paid_toward(invoice.pk) > 0:
        return False
    Invoice.objects.select_for_update().filter(pk=invoice.pk).first()
    line.delete()  # soft: the draft keeps its history
    entry.invoice_line = None
    entry.updated_by = actor
    entry.save(update_fields=["invoice_line", "updated_by", "updated_at"])
    _recount(invoice, actor)
    record_audit(
        action="invoice.line_released",
        actor=actor,
        branch=invoice.branch,
        object_type="invoice",
        object_id=invoice.pk,
        after={"entry": entry.pk, "line": line.pk},
        ip=ip,
    )
    if not invoice.lines.filter(is_deleted=False).exists():
        # Nothing left to issue: an empty draft would only block the shift close.
        from apps.billing.services.invoices import delete_draft

        delete_draft(user=actor, invoice_id=invoice.pk, ip=ip)
    return True


def _lock_own_invoice(user: User, invoice_id: int) -> Invoice:
    inv = for_user(Invoice.objects, user).filter(pk=invoice_id).first()
    if inv is None:
        raise not_found()
    return inv


def open_draft_for(patient) -> Invoice | None:
    """The patient's open draft at their branch: the invoice a completion adds its charge to."""
    return (
        Invoice.objects.filter(
            patient=patient,
            branch_id=patient.branch_id,
            status=InvoiceStatus.DRAFT,
            is_deleted=False,
        )
        .order_by("pk")
        .first()
    )


def _recount(inv: Invoice, actor: User | None = None) -> None:
    """The invoice's own total, from its own lines: charges minus reversals."""
    lines = list(inv.lines.filter(is_deleted=False))
    gross = sum(line.total_pt for line in lines if line.kind == LineKind.CHARGE)
    reversed_pt = sum(line.total_pt for line in lines if line.kind == LineKind.REVERSAL)
    inv.gross_pt = gross
    inv.discount_pt = 0
    inv.invoice_discount_pt = 0
    inv.total_pt = max(gross - reversed_pt, 0)
    if actor is not None:
        inv.updated_by = actor
    inv.save(
        update_fields=[
            "gross_pt",
            "discount_pt",
            "invoice_discount_pt",
            "total_pt",
            "updated_by",
            "updated_at",
        ]
    )


def _add_line(invoice: Invoice, entry: ToothEntry, actor: User) -> InvoiceLine:
    """One completed procedure as one line, at the price frozen on the entry."""
    procedure = entry.procedure_type.billing_procedure
    share = patient_share_pt(entry)
    # Over every row, released ones included: a released line keeps its position and the
    # (invoice, position) index counts it, so reusing that number crashes the insert
    # (reviewer, 5 Dec: uniq_line_position on position 11 after an entry was taken back).
    top = InvoiceLine.all_objects.filter(invoice=invoice).aggregate(top=Max("position"))["top"]
    position = (top or 0) + 1
    line = InvoiceLine.objects.create(
        invoice=invoice,
        position=position,
        procedure=procedure,
        name_ar=procedure.name_ar,
        tooth=entry.tooth,
        doctor_id=entry.completed_by_id or entry.doctor_id or actor.pk,
        price=entry.price,
        quantity=1,
        unit_price_pt=share,
        discount_pt=0,
        discount_reason="",
        total_pt=share,
        created_by=actor,
        updated_by=actor,
    )
    entry.invoice_line = line
    entry.updated_by = actor
    entry.save(update_fields=["invoice_line", "updated_by", "updated_at"])
    return line


@transaction.atomic
def attach_completed_entry(
    entry: ToothEntry, *, actor: User, ip: str | None = None
) -> Invoice | None:
    """Bill a completed procedure the moment its price is frozen.

    This is the system's act, not a billing right: the doctor who completed the procedure gains
    nothing here (MONEY-RULES 21) and the audit row names the completion that caused it. With no
    draft open for the patient the completion issues a numbered bill for this procedure alone, with
    no drawer on it; a draft someone is already building by hand takes the line and stays a draft.

    Returns None - and the money stays in the patient's balance (rule 32) - when there is nothing
    to bill or nowhere to put it: no price, nothing left for the patient, or no drawer open in the
    branch. A completion is never refused because of billing.
    """
    if entry.status not in COMPLETED:
        return None
    if entry.invoice_line_id is not None:
        return entry.invoice_line.invoice
    if patient_share_pt(entry) <= 0:
        return None
    if entry.price_id is None or entry.procedure_type.billing_procedure_id is None:
        return None
    patient = entry.patient
    # One draft per visit, under concurrency: every completion for this patient queues on the
    # patient row, so two doctors finishing at the same instant find the same draft instead of
    # opening two (reviewer, 5 Dec: six concurrent completions made six drafts).
    Patient.objects.select_for_update().get(pk=patient.pk)
    # Rule 26 applies to the system's draft too: never a draft for a company we are not billing.
    # It raises, the savepoint rolls back, and the completion stands with its money in the balance.
    _check_payer(patient)
    invoice = open_draft_for(patient)
    if invoice is not None:
        # Someone is already assembling a bill for this patient by hand. The completion joins that
        # draft and never issues a second bill for the same visit: two bills for one visit is a
        # double charge waiting to happen, and the person building it decides when it issues
        # (Youssef, 6 Dec).
        line = _add_line(invoice, entry, actor)
        _recount(invoice, actor)
        record_audit(
            action="invoice.draft_from_completion",
            actor=actor,
            branch=invoice.branch,
            object_type="invoice",
            object_id=invoice.pk,
            after={"entry": entry.pk, "line": line.pk, "total": invoice.total_pt},
            ip=ip,
        )
        return invoice
    # No draft open: the completion issues its own numbered bill, for this procedure alone and
    # with no drawer on it. The bill belongs to the branch until someone takes money on it, so a
    # doctor finishing a procedure can never lock a cashier's drawer or choose one for them, and no
    # older unbilled procedure is swept in: a total bigger than the procedure the doctor just
    # finished is how a patient stops trusting the number (Youssef, 6 Dec).
    from apps.billing.services import invoices as invoice_service

    invoice = Invoice.objects.create(
        patient=patient,
        payer_type=patient.payer_type,
        company_id=patient.company_id,
        medical_card_number=patient.medical_card_number,
        branch_id=patient.branch_id,
        doctor_id=entry.completed_by_id or entry.doctor_id,
        shift=None,
        invoice_date=today_cairo(),
        created_by=actor,
        updated_by=actor,
    )
    line = _add_line(invoice, entry, actor)
    _recount(invoice, actor)
    invoice = invoice_service.issue(user=actor, invoice_id=invoice.pk, ip=ip)
    record_audit(
        action="invoice.issued_from_completion",
        actor=actor,
        branch=invoice.branch,
        object_type="invoice",
        object_id=invoice.pk,
        after={
            "entry": entry.pk,
            "line": line.pk,
            "total": invoice.total_pt,
            "number": invoice.number,
        },
        ip=ip,
    )
    return invoice


@transaction.atomic
def charge_moved_to_patient(
    entry: ToothEntry, amount_pt: int, *, actor: User, ip: str | None = None
) -> InvoiceLine | None:
    """Bill the patient the share a late company answer moved onto them.

    The line that already carries the procedure is never edited and never deleted (Youssef,
    7 Dec): what the company stopped carrying becomes a second charge beside it. It joins the
    patient's open draft when the desk is building one, and otherwise issues a bill of its own, so
    the money stays collectable even when the first bill was already paid. The entry keeps
    pointing at its first line, which is why nothing here touches `entry.invoice_line`.
    """
    if amount_pt <= 0:
        return None
    if entry.price_id is None or entry.procedure_type.billing_procedure_id is None:
        raise InvariantViolation(
            "That procedure has no price to put the difference against.",
            code="entry_not_priced",
        )
    patient = entry.patient
    # The lock the completion takes: two decisions on one patient queue here instead of opening
    # two bills at the same instant.
    Patient.objects.select_for_update().get(pk=patient.pk)
    # Rule 26 holds for this bill too: never a bill for a company we are not billing.
    _check_payer(patient)
    procedure = entry.procedure_type.billing_procedure
    doctor_id = entry.completed_by_id or entry.doctor_id or actor.pk
    invoice = open_draft_for(patient)
    made_here = invoice is None
    if made_here:
        invoice = Invoice.objects.create(
            patient=patient,
            payer_type=patient.payer_type,
            company_id=patient.company_id,
            medical_card_number=patient.medical_card_number,
            branch_id=patient.branch_id,
            doctor_id=doctor_id,
            shift=None,
            invoice_date=today_cairo(),
            created_by=actor,
            updated_by=actor,
        )
    top = InvoiceLine.all_objects.filter(invoice=invoice).aggregate(top=Max("position"))["top"]
    line = InvoiceLine.objects.create(
        invoice=invoice,
        position=(top or 0) + 1,
        procedure=procedure,
        name_ar=f"{procedure.name_ar} (فرق تحمل المريض)"[:120],
        tooth=entry.tooth,
        doctor_id=doctor_id,
        price=entry.price,
        quantity=1,
        unit_price_pt=amount_pt,
        discount_pt=0,
        discount_reason="",
        total_pt=amount_pt,
        created_by=actor,
        updated_by=actor,
    )
    _recount(invoice, actor)
    if made_here:
        from apps.billing.services import invoices as invoice_service

        invoice = invoice_service.issue(user=actor, invoice_id=invoice.pk, ip=ip)
    record_audit(
        action="invoice.charge_from_decision",
        actor=actor,
        branch=invoice.branch,
        object_type="invoice",
        object_id=invoice.pk,
        after={
            "entry": entry.pk,
            "line": line.pk,
            "amount_pt": amount_pt,
            "total": invoice.total_pt,
        },
        ip=ip,
    )
    return line


def reverse_moved_charge(
    invoice_line: InvoiceLine, *, reason: str, actor: User, ip: str | None = None
) -> Invoice | None:
    """Take back the extra charge a company answer put on the patient's bill (قرار تنفيذي، 8 Dec).

    An issued bill is corrected the way this app already corrects one: a reversal line beside the
    charge and a credit for anything the bill took beyond its new total, never an amount edited in
    place. A draft is still editable, so the charge leaves it and the draft is recomputed from its
    live lines, the same way a draft edit does, and a draft left with nothing is discarded. Either
    way the patient ends where they were before the charge, and the bill still shows why it went.
    """
    from apps.billing.models import (
        Invoice,
        InvoiceLine,
        InvoiceStatus,
        LineKind,
        PatientCredit,
        Shift,
    )
    from apps.billing.services.common import (
        lock_shifts,
        open_shift_of,
        paid_toward,
    )
    from apps.billing.services.invoices import apply_totals, delete_draft, totals_from_lines

    if invoice_line is None:
        return None
    inv = Invoice.objects.select_for_update(of=("self",)).get(pk=invoice_line.invoice_id)
    before = {"gross_pt": inv.gross_pt, "total_pt": inv.total_pt}
    reversal = None
    credit = None
    if inv.status == InvoiceStatus.DRAFT:
        invoice_line.delete()  # soft: the draft keeps its history
        apply_totals(inv, totals_from_lines(inv))
        inv.updated_by = actor
        inv.save()
        if not InvoiceLine.objects.filter(invoice=inv, is_deleted=False).exists():
            delete_draft(user=actor, invoice_id=inv.pk, ip=ip)
    else:
        if InvoiceLine.all_objects.filter(reversal_of=invoice_line, is_deleted=False).exists():
            return inv  # corrected once already
        # The same rule the chart's undo applies to a paid bill: reversing a charge that took
        # money needs a drawer to record it on, and the person hears that once, before anything is
        # written, instead of the credit failing halfway through (reviewer, 8 Dec).
        shift = open_shift_of(actor, inv.branch_id)
        if shift is None:
            shift = (
                Shift.objects.filter(branch_id=inv.branch_id, closed_at__isnull=True)
                .order_by("-opened_at", "-pk")
                .first()
            )
        lock_shifts(
            actor, {s for s in (shift.pk if shift else None, inv.shift_id) if s is not None}
        )
        if shift is None and paid_toward(inv.pk) > 0:
            raise InvariantViolation(
                "مفيش شفت مفتوح في الفرع عشان التراجع يتسجل.", code="no_open_shift"
            )
        top = max([x.position for x in InvoiceLine.all_objects.filter(invoice=inv)] + [0])
        reversal = InvoiceLine.objects.create(
            invoice=inv,
            position=top + 1,
            procedure=invoice_line.procedure,
            name_ar=invoice_line.name_ar,
            tooth=invoice_line.tooth,
            doctor=invoice_line.doctor,
            price=invoice_line.price,
            quantity=1,
            unit_price_pt=invoice_line.unit_price_pt,
            discount_pt=0,
            discount_reason="",
            total_pt=invoice_line.total_pt,
            kind=LineKind.REVERSAL,
            reversal_of=invoice_line,
            created_by=actor,
            updated_by=actor,
        )
        apply_totals(inv, totals_from_lines(inv))
        inv.updated_by = actor
        inv.save()
        # What the bill took from the patient's credit and deposits goes back where it came
        # from first; only the cash it still holds beyond its new total becomes a credit of its
        # own (rule 37), so nothing the bill held is left stranded on a bill that no longer
        # needs it.
        from apps.billing.services.credits import give_back_held

        cash_excess = give_back_held(inv, user=actor)
        if cash_excess > 0:
            # Rule 11 holds at every instant: what the bill took beyond its new total is a credit
            # the clinic holds for the patient, written in the same transaction.
            credit = PatientCredit.objects.create(
                branch=inv.branch,
                patient=inv.patient,
                invoice=inv,
                amount_pt=cash_excess,
                reason=reason[:300],
                shift=shift,
                created_by=actor,
                updated_by=actor,
            )
    record_audit(
        action="invoice.charge_reversed",
        actor=actor,
        branch=inv.branch,
        object_type="invoice",
        object_id=inv.pk,
        before=before,
        after={
            "gross_pt": inv.gross_pt,
            "total_pt": inv.total_pt,
            "reversal_line": reversal.pk if reversal else None,
            "credit": credit.pk if credit else None,
            "reason": reason[:300],
        },
        ip=ip,
    )
    return inv


def decision_charges(entry: ToothEntry) -> list[InvoiceLine]:
    """The extra charges a company decision put on this patient's bill, that still stand.

    The adjustment row the decision wrote carries the pointer to the bill line it put on the
    patient, so the charge is found from the books, never by reading the audit table. The audit row
    stays the record of what happened, not the index (قرار تنفيذي، 8 Dec).
    """
    from apps.billing.models import InvoiceLine
    from apps.insurance.models import EntryAdjustment

    ids = set(
        EntryAdjustment.objects.filter(entry=entry, charge_invoice_line__isnull=False).values_list(
            "charge_invoice_line_id", flat=True
        )
    )
    if not ids:
        return []
    lines = list(InvoiceLine.objects.filter(pk__in=ids).select_related("invoice"))
    return [
        line
        for line in lines
        if not InvoiceLine.all_objects.filter(reversal_of=line, is_deleted=False).exists()
    ]


def reverse_decision_charges(
    entry: ToothEntry, *, reason: str, actor: User, ip: str | None = None
) -> list[Invoice]:
    """Take back every charge a company decision left on this patient's bill for this procedure."""
    reversed_invoices = []
    for line in decision_charges(entry):
        invoice = reverse_moved_charge(line, reason=reason, actor=actor, ip=ip)
        if invoice is not None:
            reversed_invoices.append(invoice)
    return reversed_invoices


def backfill_decision_charge_pointers() -> tuple[int, int, int]:
    """Point the adjustments already on the books at the charge each one put on a patient's bill.

    Before the pointer existed the only record of a charge was the audit row this module writes
    when it makes one, invoice.charge_from_decision, carrying the entry and the line. This reads
    those rows once, matches each to the one adjustment for that entry whose patient share is
    exactly the charge, and points it. Anything it cannot match with certainty is left alone and
    counted, never guessed: an unmatched charge keeps standing, and the migration reports the
    count rather than failing on it. Returns (found, matched, unmatched).
    """
    from apps.billing.models import InvoiceLine
    from apps.core.models import AuditLog
    from apps.insurance.models import EntryAdjustment

    found = matched = unmatched = 0
    for row in AuditLog.objects.filter(action="invoice.charge_from_decision").order_by("pk"):
        after = row.after or {}
        entry_id, line_id = after.get("entry"), after.get("line")
        if not entry_id or not line_id:
            continue
        found += 1
        line = InvoiceLine.all_objects.filter(pk=line_id).first()
        if line is None:
            unmatched += 1
            continue
        candidates = list(
            EntryAdjustment.objects.filter(
                entry_id=entry_id,
                charge_invoice_line__isnull=True,
                patient_share_delta_pt=line.total_pt,
            )
        )
        if len(candidates) != 1:
            unmatched += 1
            continue
        candidates[0].charge_invoice_line_id = line.pk
        candidates[0].save(update_fields=["charge_invoice_line", "updated_at"])
        matched += 1
    return found, matched, unmatched
