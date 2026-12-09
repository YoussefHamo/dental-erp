"""Money reads. Everything derived (paid, remaining, balances) is computed here, never stored."""

from __future__ import annotations

from django.db.models import (
    Case,
    F,
    IntegerField,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce

from apps.billing.models import (
    Advance,
    AdvanceUse,
    CreditUse,
    DoctorBilling,
    Invoice,
    InvoiceStatus,
    PatientCredit,
    Payment,
    PaymentKind,
    Procedure,
    ProcedurePrice,
    RefundRequest,
    Shift,
)
from apps.billing.services.common import (
    advance_remaining_pt,
    credit_left_pt,
    credits_applied_pt,
    late_drops_pt,
    paid_toward,
    today_cairo,
)
from apps.billing.services.installments import plan_status
from apps.billing.services.pricing import newest_price
from apps.chart.models import ProcedureStatus, ToothEntry
from apps.core.models import User
from apps.core.permissions_registry import P, RoleCode
from apps.core.selectors import for_user


def invoices_for_user(user: User) -> QuerySet[Invoice]:
    return for_user(
        Invoice.objects.select_related(
            "patient",
            "doctor",
            "branch",
            "shift",
            "shift__counter",
            "company",
            "created_by",
            "updated_by",
        ),
        user,
    ).order_by("-id")


def payments_for_user(user: User) -> QuerySet[Payment]:
    return for_user(Payment.objects.select_related("created_by", "updated_by", "shift"), user)


def scoped_to_own_shifts(user: User) -> bool:
    """Whether this person's money lists answer for their own shifts only (MONEY-RULES 38).

    Reception holds `money.own_shift`; the manager, the accountant and the reviewer do not. The
    owner is never narrowed:
    they hold every permission by construction, and spec 03 has the owner reading every branch. It
    narrows what a list shows, never what one invoice allows: collecting on an old debt and
    reprinting a patient's receipt stay the desk's work, so `invoices_for_user` and
    `payments_for_user` keep their branch scope and only the lists below narrow."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.role.code == RoleCode.OWNER.value:
        return False
    return user.has_permission_code(P.MONEY_OWN_SHIFT)


def _received_pt() -> object:
    """What an invoice has received, as SQL: payments minus refunds plus the deposits it took.

    The same arithmetic as `invoice_money`'s `paid`, so a list filtered by it and a row printed by
    it cannot disagree."""
    signed = Case(
        When(kind=PaymentKind.PAYMENT, then=F("amount_pt")),
        default=-F("amount_pt"),
        output_field=IntegerField(),
    )
    payments = (
        Payment.objects.filter(invoice=OuterRef("pk"))
        .order_by()
        .values("invoice")
        .annotate(t=Sum(signed))
        .values("t")
    )
    uses = (
        AdvanceUse.objects.filter(invoice=OuterRef("pk"), is_deleted=False)
        .order_by()
        .values("invoice")
        .annotate(t=Sum("amount_pt"))
        .values("t")
    )
    credit_uses = (
        CreditUse.objects.filter(invoice=OuterRef("pk"), is_deleted=False)
        .order_by()
        .values("invoice")
        .annotate(t=Sum("amount_pt"))
        .values("t")
    )
    return (
        Coalesce(Subquery(payments, output_field=IntegerField()), Value(0))
        + Coalesce(Subquery(uses, output_field=IntegerField()), Value(0))
        + Coalesce(Subquery(credit_uses, output_field=IntegerField()), Value(0))
    )


def invoices_in_money_scope(user: User) -> QuerySet[Invoice]:
    """The invoices a money list shows (MONEY-RULES 38).

    Without the capability, the branch's invoices, as before. With it, the ones this shift can act
    on: an issued invoice that still owes something (collecting an old debt is today's cash), an
    invoice of the user's own shift (their drawer's history, draft to void), and an invoice they
    have taken money on (so the last payment does not make the row vanish under the receipt).

    A patient's own file is not this list: it asks for that patient and reads `invoices_for_user`,
    because the balance printed beside it is the patient's whole debt, not a shift's."""
    qs = invoices_for_user(user)
    if not scoped_to_own_shifts(user):
        return qs
    return (
        qs.annotate(received_pt=_received_pt())
        .filter(
            Q(status=InvoiceStatus.ISSUED, total_pt__gt=F("received_pt"))
            | Q(shift__user=user)
            | Q(payments__shift__user=user)
        )
        .distinct()
    )


def payments_in_money_scope(user: User) -> QuerySet[Payment]:
    """The payments a money list shows: the branch's, or with the capability the ones this person
    took in their own shifts (MONEY-RULES 38). A receipt for one named payment is not a list and
    keeps the branch scope, so a patient can always have a copy of what they paid."""
    qs = payments_for_user(user)
    if scoped_to_own_shifts(user):
        qs = qs.filter(shift__user=user)
    return qs


def refund_requests_for_user(user: User) -> QuerySet[RefundRequest]:
    """Refund requests in the caller's branches (MONEY-RULES 39).

    A cashier with `money.own_shift` sees the asks their own drawers answer for - the payments they
    took - so the queue is never the branch's money under someone else's name (rule 38). The
    reviewer and the manager see the branch's.
    """
    qs = for_user(
        RefundRequest.objects.select_related(
            "invoice",
            "invoice__patient",
            "invoice__branch",
            "invoice__company",
            "payment",
            "requested_by",
            "decided_by",
            "created_by",
            "updated_by",
            "paid_payment",
            "paid_by",
            "voucher_first_printed_by",
            "voucher_last_printed_by",
            "canceled_by",
        ),
        user,
    ).order_by("-requested_at", "-pk")
    if scoped_to_own_shifts(user):
        qs = qs.filter(payment__shift__user=user)
    return qs


def shifts_for_user(user: User) -> QuerySet[Shift]:
    """A reviewer sees the branch's drawers; everyone else sees the ones they stood behind.

    The money capability narrows a reviewer too, if a branch ever hands it to one (MONEY-RULES 38).
    """
    qs = for_user(
        Shift.objects.select_related(
            "user", "branch", "reviewed_by", "closed_by", "created_by", "updated_by"
        ),
        user,
    ).order_by("-opened_at", "-id")
    if scoped_to_own_shifts(user) or not user.has_permission_code(P.SHIFTS_REVIEW):
        qs = qs.filter(user=user)
    return qs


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
    # A decision that took money back off an issued bill is never written into the bill, so the
    # drop comes off here: it is what the company now carries instead of the patient (Main, 8 Dec).
    # The whole drop comes off, so what he paid beyond the bill's new ask shows as a credit the
    # refund requests name, never as money that silently vanished.
    unpaid -= sum(drop["amount_pt"] for drop in late_drops_pt(invoices))
    # Whatever of a deposit the invoices have not used yet is still the patient's money.
    deposits = Advance.objects.filter(patient_id=patient_id, is_deleted=False)
    deposit_pt = 0
    for adv in deposits:
        deposit_pt += advance_remaining_pt(adv)
    # What the clinic still holds: a credit a later invoice took is already off that invoice's
    # unpaid above, and one refunded out is gone (rule 37).
    credits = sum(
        credit_left_pt(inv_)
        for inv_ in Invoice.objects.filter(
            pk__in=PatientCredit.objects.filter(patient_id=patient_id, is_deleted=False).values(
                "invoice_id"
            )
        )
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
        "credit_applied_pt": credits_applied_pt(inv.pk)
        if inv.status == InvoiceStatus.ISSUED
        else 0,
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
