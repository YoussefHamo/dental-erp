"""Money reads. Everything derived (paid, remaining, balances) is computed here, never stored."""

from __future__ import annotations

from django.db.models import Q, QuerySet, Sum

from apps.billing.models import (
    Advance,
    DoctorBilling,
    Invoice,
    InvoiceStatus,
    PatientCredit,
    Payment,
    Procedure,
    ProcedurePrice,
    Shift,
)
from apps.billing.services.common import (
    advance_remaining_pt,
    paid_toward,
    today_cairo,
)
from apps.billing.services.installments import plan_status
from apps.billing.services.pricing import newest_price
from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.models import User
from apps.core.selectors import for_user


def invoices_for_user(user: User) -> QuerySet[Invoice]:
    return for_user(
        Invoice.objects.select_related("patient", "doctor", "branch", "shift", "company"), user
    ).order_by("-id")


def payments_for_user(user: User) -> QuerySet[Payment]:
    return for_user(Payment.objects.select_related("created_by", "shift"), user)


def shifts_for_user(user: User) -> QuerySet[Shift]:
    return for_user(
        Shift.objects.select_related("user", "branch", "reviewed_by", "closed_by"), user
    ).order_by("-opened_at", "-id")


def paid_state(total_pt: int, paid_pt: int) -> str:
    if paid_pt <= 0:
        return "unpaid"
    return "paid" if paid_pt >= total_pt else "partial"


def patient_balance_pt(user: User, patient_id: int) -> int:
    """What the patient still owes (MONEY-RULES 32).

    The chart is the source: the patient share frozen on every completed procedure counts, whether
    it is already on an invoice or not. What the patient has handed over comes off it - payments on
    issued invoices and deposits still unapplied - so nothing is counted twice and a voided invoice
    leaves only its completed procedures owing."""
    # A procedure counts here while no ISSUED invoice carries it: unbilled, or sitting on a draft
    # that could still be discarded. Only Completed counts (rule 27); outside has no price.
    counts_here = ToothEntry.objects.filter(
        patient_id=patient_id, status=ProcedureStatus.COMPLETED
    ).filter(Q(invoice_line__isnull=True) | Q(invoice_line__invoice__status=InvoiceStatus.DRAFT))
    unbilled = counts_here.aggregate(t=Sum("patient_share_pt"))["t"] or 0
    # A decision that arrived after completion moves the money beside the snapshot (rule 35).
    from apps.insurance.models import EntryAdjustment

    unbilled += (
        EntryAdjustment.objects.filter(entry__in=counts_here).aggregate(
            t=Sum("patient_share_delta_pt")
        )["t"]
        or 0
    )
    invoices = for_user(
        Invoice.objects.filter(patient_id=patient_id, status=InvoiceStatus.ISSUED), user
    )
    unpaid = 0
    for inv in invoices:
        # An undo can drop the total below what was received; the excess sits in a credit row
        # (rule 37) and comes off below, so the invoice itself never owes less than nothing.
        unpaid += max(inv.total_pt - paid_toward(inv.pk), 0)
    # Whatever of a deposit the invoices have not used yet is still the patient's money.
    deposits = Advance.objects.filter(patient_id=patient_id, is_deleted=False)
    deposit_pt = 0
    for adv in deposits:
        deposit_pt += advance_remaining_pt(adv)
    credits = (
        PatientCredit.objects.filter(patient_id=patient_id, is_deleted=False).aggregate(
            t=Sum("amount_pt")
        )["t"]
        or 0
    )
    return int(unbilled) + unpaid - deposit_pt - int(credits)


def catalogue(user: User, branch_id: int, doctor_id: int | None, on, company=None) -> list[dict]:
    """Procedures with today's price for this branch and the doctor's grade, from the cash list or
    the given company's list. A procedure the company does not list has no price (null)."""
    billing = (
        DoctorBilling.objects.select_related("grade").filter(doctor_id=doctor_id).first()
        if doctor_id
        else None
    )
    rows = []
    for proc in Procedure.objects.filter(is_active=True).order_by("category", "name_ar"):
        price = None
        if billing is not None:
            # This branch's own row, else the center row it inherits (MONEY-RULES 4).
            price = newest_price(proc, branch_id, billing.grade, on, company)
        rows.append(
            {
                "id": proc.pk,
                "code": proc.code,
                "name_ar": proc.name_ar,
                "category": proc.category,
                "unit_price_pt": price.amount_pt if price else None,
                # "branch": this branch's own row; "center": the row it inherits. The same label
                # the price list carries, so a quote and the book cannot disagree (MONEY-RULES 4).
                "price_source": None
                if price is None
                else ("branch" if price.branch_id else "center"),
            }
        )
    return rows


def invoice_credit_pt(invoice_id: int) -> int:
    """What the clinic holds for the patient on this invoice (rule 37)."""
    return int(
        PatientCredit.objects.filter(invoice_id=invoice_id, is_deleted=False).aggregate(
            t=Sum("amount_pt")
        )["t"]
        or 0
    )


def invoice_money(inv: Invoice) -> dict:
    paid = paid_toward(inv.pk) if inv.status != InvoiceStatus.DRAFT else 0
    # An undo can drop the total below what was received; the excess is a credit row (rule 37)
    # and the invoice itself never owes less than nothing.
    credit = invoice_credit_pt(inv.pk) if inv.status == InvoiceStatus.ISSUED else 0
    return {
        "gross_pt": inv.gross_pt,
        "discount_pt": inv.discount_pt,
        "invoice_discount_pt": inv.invoice_discount_pt,
        "total_pt": inv.total_pt,
        "paid_pt": paid,
        "credit_pt": credit,
        "remaining_pt": 0 if inv.status == InvoiceStatus.VOID else max(inv.total_pt - paid, 0),
        "paid_state": "void"
        if inv.status == InvoiceStatus.VOID
        else paid_state(inv.total_pt, paid),
    }


def overdue_invoices(user: User, branch_id: int | None = None):
    """Issued invoices with an overdue installment part."""
    qs = invoices_for_user(user).filter(status=InvoiceStatus.ISSUED, plans__is_active=True)
    qs = qs.filter(plans__parts__due_date__lt=today_cairo()).distinct()
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    out = []
    for inv in qs:
        st = plan_status(inv)
        if st and st["overdue"]:
            out.append((inv, st))
    return out


def company_price_rows(company):
    """A company's price list: ProcedurePrice rows that point at it, newest first per item."""
    return (
        ProcedurePrice.objects.filter(company=company)
        .select_related("procedure", "branch", "grade")
        .order_by("procedure__name_ar", "branch__code", "grade__sort", "-effective_from")
    )
