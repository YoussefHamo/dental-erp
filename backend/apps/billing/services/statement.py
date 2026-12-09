"""The patient's statement: his own money, oldest first, with the balance after every row.

The statement is the patient's side only (Youssef, 7 Dec). What he owes, what he paid, what is
left. A corporate patient's row carries his own share; the company's share, its approvals and what
it owes stay on the approvals screens.

The rows come from what already exists, so the screen owes the model nothing:

- a completed procedure is a charge of the patient's frozen share (`patient_share_pt`);
- a bill's own line with no chart entry behind it (a hand-built charge) is the patient's whole
  line, because there is no split to read;
- a reversal subtracts the same share the charge put on: amounts are always stored positive and
  the sign comes from the kind (MONEY-RULES 37);
- a payment adds and a refund subtracts, and both are the money that moved;
- a deposit is money in when it is taken, and its `AdvanceUse` is that same money paying a named
  bill, never a fresh payment, so a deposit is never counted twice;
- a discount taken off the bill itself comes off what he owes, as its own خصم row: a statement
  that ignored it would print a balance higher than the real one. It carries the bill's whole
  discount, and a corporate patient's charge rows carry his frozen share, so the two do not net
  there: prorating it is an open question for the owner (docs/spec/08-open-questions.md), not a
  rule this module invents;
- a decision that lands after the procedure was completed moves the money beside the freeze
  (rule 35), and shows as its own تسوية row on the day it landed;
- an undo that drops a bill below what the patient already paid leaves a `PatientCredit` (rule 37):
  the clinic holding his money. It is neither a payment nor a deposit, so it is its own line -
  رصيد لصالح المريض - and it does not move the balance, because the money it names is already on
  the statement as the payment that carried it. Counting it again would take the same money off
  the balance twice.

Rows are ordered by the day, then by the moment the money moved, so a row's running balance is what
was left at that moment and a charge that lands later in the same day cannot sit above an earlier
payment and inflate it. A receipt reads its own row's balance rather than doing the sum again.

Credit balances and instalment plans are not in this view yet, and the screen says so rather than
quietly leaving them out.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from datetime import timezone as dt_timezone

from django.db.models import Q
from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import (
    Advance,
    AdvanceUse,
    CreditUse,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    LineKind,
    PatientCredit,
    Payment,
    PaymentKind,
)
from apps.billing.services.common import late_drops_pt
from apps.chart.models import ProcedureStatus, ToothEntry


@dataclass(frozen=True)
class Row:
    """One line of the statement.

    `amount_pt` is what the row shows; `counts` says whether it moves the balance. A deposit's use
    is the only row that does not: the money was counted when it was taken, so applying it to a
    bill says where it went, and counting it again would take it off the balance twice.
    """

    date: object
    kind: str
    label: str
    reference: str
    amount_pt: int
    counts: bool = True
    # When it happened, to the minute where the record knows it. The day alone cannot order two
    # rows on the same day, and a charge that lands after a payment would then sit above it and
    # make the payment's own balance say more was owed than was owed at the time (Main, 7 Dec).
    at: object = None
    # When the record behind the row came into being. A reversal is dated by its bill, so on the
    # statement it sorts above the payment that came before it - right for reading the money in
    # order, wrong for "what was left at that moment". Existence answers that question (reviewer,
    # 7 Dec).
    exists_at: object = None
    # The record behind the row, when it has one. A payment and a refund carry their own payment's
    # id, so a receipt finds its own row here instead of matching on amount and date, and the
    # drawer the money landed in rides along with it (Main, 7 Dec).
    payment_id: int | None = None
    invoice_id: int | None = None
    shift: dict | None = None

    def as_dict(self, balance_pt: int) -> dict:
        return {
            "date": self.date.isoformat() if self.date else None,
            "kind": self.kind,
            "label": self.label,
            "reference": self.reference,
            "amount_pt": self.amount_pt,
            "counts": self.counts,
            "balance_pt": balance_pt,
            "payment_id": self.payment_id,
            "invoice_id": self.invoice_id,
            "shift": self.shift,
        }


# The order a reader follows the money in: what he was charged, the correction to it, the deposit
# he left, what that deposit paid, the money that actually moved, then the credit that names an
# excess. Sorting by the kind's name instead put a payment above the reversal that explains it, and
# the screen read as "you owe 3000 and are owed 3000" at the same time.
_ORDER = {
    "charge": 0,
    "reversal": 1,
    "discount": 2,
    "adjustment": 3,
    "advance": 4,
    "advance_used": 5,
    "credit_used": 5,
    "payment": 6,
    "refund": 7,
    "credit": 8,
}


def _day(at) -> object:
    """The clinic's own day for a moment.

    A payment taken at 00:30 Cairo is stored under the previous UTC day, so its row would land on
    yesterday's date on the statement and on the receipt (reviewer, 7 Dec).
    """
    return timezone.localtime(at, CAIRO).date() if at else None


def _instant(at) -> datetime:
    """A row's place in its day. A row whose record carries no moment sorts with the day's start.

    A datetime, not a number: money here is held in piasters as integers, and the thing rows are
    ordered by follows the same rule (test_invoices guards it).
    """
    return at if at else datetime.min.replace(tzinfo=dt_timezone.utc)


def _tooth(entry: ToothEntry) -> str:
    return f" · {entry.tooth}" if entry.tooth else ""


def drawer_block(payment: Payment) -> dict:
    """The drawer a payment landed in: the shift, its cashier, and the counter when there is one.

    The shift is the drawer (models.Shift: "one cashier's drawer in one branch, from open to
    close"), so there is no second thing to look up. The window and `is_open` are printed as they
    stand now: a receipt for money taken in a drawer that has since closed says so rather than
    pretending the drawer is still open.
    """
    shift = payment.shift
    return {
        "id": shift.pk,
        "cashier": shift.user.full_name,
        "counter": shift.counter.name_ar if shift.counter_id else None,
        "opened_at": shift.opened_at.isoformat(),
        "closed_at": shift.closed_at.isoformat() if shift.closed_at else None,
        "is_open": shift.closed_at is None,
    }


def bill_as_of(payment: Payment) -> dict:
    """The bill as it stood when this payment was taken, and what was left on it afterwards.

    The invoice's stored totals are its own arithmetic; this only takes away what did not exist
    yet at that moment - the lines added later (an undo adds a reversal line rather than editing
    the old one, so a bill can still change after the money was taken) and the payments that came
    after this one. A receipt printed from the invoice's figures today would grow after the fact.
    """
    inv = payment.invoice
    gross = inv.gross_pt
    discount = inv.discount_pt
    for line in inv.lines.filter(created_at__gt=payment.received_at):
        sign = 1 if line.kind == LineKind.CHARGE else -1
        gross -= sign * line.quantity * line.unit_price_pt
        discount -= sign * line.discount_pt
    total = gross - discount - inv.invoice_discount_pt
    paid = 0
    for other in inv.payments.filter(
        Q(received_at__lt=payment.received_at)
        | Q(received_at=payment.received_at, pk__lte=payment.pk)
    ):
        paid += other.amount_pt if other.kind == PaymentKind.PAYMENT else -other.amount_pt
    return {
        "gross_pt": gross,
        "discount_pt": discount,
        "total_pt": total,
        "paid_pt": paid,
        "remaining_pt": max(total - paid, 0),
    }


def bill_paper(patient_id: int, invoice_id: int) -> dict:
    """One bill's own paper, built from the ledger rather than from a stored document.

    The paper prints the bill's lines, its discounts and its total, every payment taken against it
    with the drawer it landed in and when, and what is left. The one kind of line that can appear
    after the bill was issued is the doctor's reversal, and it prints: the paper has to close, and
    a bill that says 3,000 while the ledger says nothing is owed contradicts the system that
    printed it (review, 8 Dec). The figures that move after issue - what is left, the credit the
    clinic holds - carry that in words.
    """
    inv = Invoice.objects.select_related("patient", "branch__center", "doctor").get(
        pk=invoice_id, patient_id=patient_id
    )
    # A draft has no issue moment yet, and its row is written before its own lines, so filtering a
    # draft by its created_at would print an empty bill. For a draft the moment is now; for an
    # issued bill it is the moment it was issued.
    moment = None if inv.status == InvoiceStatus.DRAFT else (inv.issued_at or inv.created_at)
    # Every line prints. Nothing can be added to an issued bill except a reversal, and a reversal
    # that did not print would leave the paper's total disagreeing with the invoice's own.
    lines = list(inv.lines.order_by("position"))
    # The bill's money is read the way the invoice reads its own (totals_from_lines): a charge
    # whose reversal is on the bill no longer stands, and neither its price nor its discount
    # counts. The paper prints both lines, the reversal negative, so the lines add up to the
    # printed gross and the total is the invoice's own.
    reversed_ids = {
        ln.reversal_of_id
        for ln in lines
        if ln.kind == LineKind.REVERSAL and ln.reversal_of_id is not None
    }
    standing = [ln for ln in lines if ln.kind != LineKind.REVERSAL and ln.pk not in reversed_ids]
    gross = sum(ln.quantity * ln.unit_price_pt for ln in standing)
    discount = sum(ln.discount_pt for ln in standing)
    total = gross - discount - inv.invoice_discount_pt

    def printed_total(line) -> int:
        """A charge prints the price before its line discount; a reversal prints the net it stored,
        negative, the way the invoice's own paper does. The stored net is what makes the printed
        lines close: a reversal carries its charge's net, not quantity x price, so a charge with a
        quantity or a line discount still reconciles (review, 8 Dec)."""
        if line.kind == LineKind.REVERSAL:
            return -line.total_pt
        return line.quantity * line.unit_price_pt

    paid_rows = [
        row
        for row in _rows(patient_id)
        if row.invoice_id == inv.pk and row.kind in ("payment", "refund")
    ]
    paid = -sum(row.amount_pt for row in paid_rows)
    # What is left is the invoice's own current figure, never this paper's as-issued arithmetic:
    # a bill whose work was undone owes nothing and may owe the patient money, and a cancelled
    # bill asks for nothing at all.
    from apps.billing.selectors import invoice_money

    money = invoice_money(inv)
    # The paper says the bill changed after it was issued, in words, rather than leaving the
    # reader to find out that the work was reversed.
    late_reversals = [
        line
        for line in lines
        if line.kind == LineKind.REVERSAL and moment is not None and line.created_at > moment
    ]
    changed = inv.status == InvoiceStatus.VOID or bool(late_reversals)
    # How much came off the bill after it was issued, in money: the note says the amount rather
    # than only that something changed.
    cancelled = sum(-printed_total(line) for line in late_reversals)
    return {
        "invoice": {
            "id": inv.pk,
            "number": inv.number or "",
            "date": inv.invoice_date.isoformat(),
            "status": inv.status,
            "doctor": inv.doctor.full_name if inv.doctor_id else "",
        },
        "clinic": {
            "name_ar": inv.branch.center.name_ar,
            "name_en": inv.branch.center.name_en,
            "branch_ar": inv.branch.name_ar,
            "branch_code": inv.branch.code,
        },
        "patient": {
            "id": inv.patient_id,
            "full_name": inv.patient.full_name,
            "file_number": inv.patient.file_number,
        },
        "lines": [
            {
                "name_ar": line.name_ar,
                "tooth": line.tooth,
                "quantity": line.quantity,
                "unit_price_pt": line.unit_price_pt,
                "discount_pt": line.discount_pt,
                "total_pt": printed_total(line),
                "kind": line.kind,
                "is_reversal": line.kind == LineKind.REVERSAL,
            }
            for line in lines
        ],
        "gross_pt": gross,
        "line_discount_pt": discount,
        "invoice_discount_pt": inv.invoice_discount_pt,
        "total_pt": total,
        "payments": [
            {
                "payment_id": row.payment_id,
                "date": row.date.isoformat() if row.date else None,
                "kind": row.kind,
                "method": row.label,
                "amount_pt": -row.amount_pt,
                "shift": row.shift,
            }
            for row in paid_rows
        ],
        "paid_pt": paid,
        "credit_pt": money["credit_pt"],
        "cancelled_pt": cancelled,
        "remaining_now_pt": money["remaining_pt"],
        "changed_after_issue": changed,
        "is_void": inv.status == InvoiceStatus.VOID,
    }


def balance_after_payment(patient_id: int, payment_id: int) -> int | None:
    """What the patient still owed right after that payment, from this ledger's own running balance.

    Not a second calculation: it is the `balance_pt` of the payment's own row in
    `patient_statement`, so the receipt and the statement can never disagree, and a charge that
    lands tomorrow does not rewrite what a receipt printed today.
    """
    rows = _rows(patient_id)
    target = next((row for row in rows if row.payment_id == payment_id), None)
    if target is None:
        return None
    # The rows that existed when the money was taken, not the rows above this one on the screen: a
    # reversal is dated by its bill, so on the statement it sorts above the payment it came after.
    balance = 0
    for row in rows:
        if not row.counts or row.exists_at is None or row.exists_at > target.exists_at:
            continue
        if (
            row.exists_at == target.exists_at
            and row.payment_id is not None
            and row.payment_id > payment_id
        ):
            continue
        balance += row.amount_pt
    return balance


def _rows(patient_id: int) -> list[Row]:
    """Every row on the patient's account, in the order a reader follows the money."""
    rows: list[Row] = []

    for entry in (
        ToothEntry.objects.filter(patient_id=patient_id, status=ProcedureStatus.COMPLETED)
        .select_related("procedure_type", "invoice_line__invoice")
        .order_by("completed_on", "pk")
    ):
        # One date basis for a charge and the reversal that cancels it: a billed procedure is
        # dated by its bill, so a bill dated before the completion can never put the correction
        # above the row it corrects (reviewer, 7 Dec).
        line = entry.invoice_line
        billed = line is not None and line.invoice.status == InvoiceStatus.ISSUED
        # A procedure the company covers in full carries none of the patient's money: a 0.00 row
        # would put the company's procedure on his statement and tell him he owes nothing for it.
        # What the company pays stays on the approvals screens (Youssef, 8 Dec).
        #
        # The reason is the company carrying the whole gross, not a zero share on its own: a cash
        # procedure priced at 0.00 has the same zero share for a different reason and keeps its
        # row, which is the line that says nothing was charged (reviewer, 8 Dec).
        gross_pt = entry.gross_pt or 0
        if gross_pt > 0 and (entry.company_share_pt or 0) == gross_pt:
            continue
        rows.append(
            Row(
                date=line.invoice.invoice_date if billed else entry.completed_on,
                kind="charge",
                label=f"{entry.procedure_type.name_ar}{_tooth(entry)}",
                reference=(line.invoice.number or f"#{entry.pk}") if billed else f"#{entry.pk}",
                amount_pt=entry.patient_share_pt or 0,
                at=line.invoice.issued_at if billed else entry.completed_at,
                invoice_id=line.invoice_id if billed else None,
                exists_at=line.created_at if billed else entry.created_at,
            )
        )

    for line in (
        InvoiceLine.objects.filter(
            invoice__patient_id=patient_id,
            invoice__status=InvoiceStatus.ISSUED,
            chart_entries__isnull=True,
        )
        .select_related("invoice")
        .order_by("invoice__invoice_date", "pk")
    ):
        sign = 1 if line.kind == LineKind.CHARGE else -1
        rows.append(
            Row(
                date=line.invoice.invoice_date,
                kind="charge" if sign > 0 else "reversal",
                label=line.name_ar + (f" · {line.tooth}" if line.tooth else ""),
                reference=line.invoice.number or "",
                amount_pt=sign * line.total_pt,
                at=line.invoice.issued_at,
                exists_at=line.created_at,
                invoice_id=line.invoice_id,
            )
        )

    for invoice in Invoice.objects.filter(
        patient_id=patient_id,
        status=InvoiceStatus.ISSUED,
        invoice_discount_pt__gt=0,
    ).order_by("invoice_date", "pk"):
        rows.append(
            Row(
                date=invoice.invoice_date,
                kind="discount",
                label="خصم",
                reference=invoice.number or "",
                amount_pt=-invoice.invoice_discount_pt,
                at=invoice.issued_at,
                exists_at=invoice.issued_at,
                invoice_id=invoice.pk,
            )
        )

    # A late decision on a procedure no issued bill carries: the balance adds it beside the
    # freeze (rule 35), so the statement shows it on the day it landed instead of only in the
    # balance.
    from apps.insurance.models import EntryAdjustment

    unbilled = ToothEntry.objects.filter(
        patient_id=patient_id, status=ProcedureStatus.COMPLETED
    ).filter(Q(invoice_line__isnull=True) | Q(invoice_line__invoice__status=InvoiceStatus.DRAFT))
    issued = Invoice.objects.filter(patient_id=patient_id, status=InvoiceStatus.ISSUED)
    # A decision that took money back off an issued bill never enters the bill itself, so it is its
    # own row here and it moves the balance (Main, 8 Dec). A decision that put money onto the
    # patient is already a second bill, and would be counted twice if it were a row as well.
    for adjustment in EntryAdjustment.objects.filter(entry__in=unbilled, is_deleted=False).order_by(
        "applied_at", "pk"
    ):
        rows.append(
            Row(
                date=_day(adjustment.applied_at),
                kind="adjustment",
                label="تسوية",
                reference="",
                amount_pt=adjustment.patient_share_delta_pt,
                at=adjustment.applied_at,
                exists_at=adjustment.applied_at,
            )
        )
    # The same decision on a bill that is already out: the row carries the whole drop, and what he
    # paid beyond the bill's new ask is a credit the refund requests name, so the rows add up to
    # the same figure the balance does.
    for drop in late_drops_pt(issued):
        adjustment = drop["adjustment"]
        rows.append(
            Row(
                date=_day(adjustment.applied_at),
                kind="adjustment",
                label="تسوية",
                reference="",
                amount_pt=-drop["amount_pt"],
                at=adjustment.applied_at,
                exists_at=adjustment.applied_at,
            )
        )

    for payment in (
        Payment.objects.filter(invoice__patient_id=patient_id)
        .select_related("invoice", "shift__user", "shift__counter")
        .order_by("received_at", "pk")
    ):
        # Money in takes the debt down; a refund hands it back and puts it up again.
        is_payment = payment.kind == PaymentKind.PAYMENT
        rows.append(
            Row(
                date=_day(payment.received_at),
                kind="payment" if is_payment else "refund",
                label=payment.get_method_display(),
                reference=payment.invoice.number or "",
                amount_pt=-payment.amount_pt if is_payment else payment.amount_pt,
                at=payment.received_at,
                exists_at=payment.received_at,
                payment_id=payment.pk,
                invoice_id=payment.invoice_id,
                shift=drawer_block(payment),
            )
        )

    for advance in Advance.objects.filter(patient_id=patient_id, is_deleted=False).order_by(
        "received_at", "pk"
    ):
        rows.append(
            Row(
                date=_day(advance.received_at),
                kind="advance",
                label=advance.get_method_display(),
                reference=advance.reference,
                amount_pt=-advance.amount_pt,
                at=advance.received_at,
                exists_at=advance.received_at,
            )
        )

    for use in (
        AdvanceUse.objects.filter(invoice__patient_id=patient_id, is_deleted=False)
        .select_related("invoice")
        .order_by("used_at", "pk")
    ):
        rows.append(
            Row(
                date=_day(use.used_at),
                kind="advance_used",
                label="دفعة مقدمة على فاتورة",
                reference=use.invoice.number or "",
                amount_pt=use.amount_pt,
                at=use.used_at,
                exists_at=use.used_at,
                counts=False,
            )
        )

    for taken in (
        CreditUse.objects.filter(invoice__patient_id=patient_id, is_deleted=False)
        .select_related("invoice")
        .order_by("used_at", "pk")
    ):
        # The credit paying a named bill: the same money, so named and not counted (rule 37).
        rows.append(
            Row(
                date=_day(taken.used_at),
                kind="credit_used",
                label="رصيد للمريض اتخصم من فاتورة",
                reference=taken.invoice.number or "",
                amount_pt=taken.amount_pt,
                at=taken.used_at,
                exists_at=taken.used_at,
                counts=False,
            )
        )

    for credit in (
        PatientCredit.objects.filter(patient_id=patient_id, is_deleted=False)
        .select_related("invoice")
        .order_by("created_at", "pk")
    ):
        # The money is already on the statement as the payment that carried it; this line says
        # where part of it now sits, so it is named and not counted (rule 37).
        rows.append(
            Row(
                date=_day(credit.created_at),
                kind="credit",
                label="رصيد لصالح المريض",
                reference=credit.invoice.number or "",
                amount_pt=credit.amount_pt,
                at=credit.created_at,
                exists_at=credit.created_at,
                counts=False,
            )
        )

    rows.sort(key=lambda r: (r.date, _instant(r.at), _ORDER[r.kind], r.reference))
    return rows


def patient_statement(patient_id: int) -> dict:
    """The patient's rows and the three totals, in piasters, oldest first."""
    rows = _rows(patient_id)
    balance = 0
    charged = 0
    paid = 0
    out = []
    for row in rows:
        if row.counts:
            balance += row.amount_pt
            if row.kind in ("charge", "reversal", "discount", "adjustment"):
                # What he was billed: the charges, the reversals that took them back, the discount
                # the bill carried and any late decision on it.
                charged += row.amount_pt
            else:
                # Money in is a negative delta on the debt; the total the screen shows is what he
                # actually handed over, so it is the other way up.
                paid -= row.amount_pt
        out.append(row.as_dict(balance))
    return {
        "patient": patient_id,
        "rows": out,
        "totals": {"charged_pt": charged, "paid_pt": paid, "remaining_pt": balance},
    }
