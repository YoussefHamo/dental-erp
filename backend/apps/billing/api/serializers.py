"""Billing wire shapes. Amounts are EGP strings both ways (MONEY-RULES 1); the client never
sends a total (rule 2): StrictSerializer turns an unknown field into a 400."""

from __future__ import annotations

from rest_framework import serializers

from apps.appointments.services.schedule import CAIRO
from apps.billing import selectors
from apps.billing.models import (
    Invoice,
    InvoiceStatus,
    LineKind,
    Payment,
    PaymentKind,
    PaymentMethod,
    RefundRequest,
    Shift,
)
from apps.billing.money import fmt_egp, parse_egp
from apps.billing.services.common import advance_remaining_pt, branch_has_counters
from apps.billing.services.completed import company_share_pt, gross_pt, patient_share_pt
from apps.billing.services.installments import plan_status
from apps.billing.services.invoices import LineIn
from apps.billing.services.statement import balance_after_payment, bill_as_of, drawer_block
from apps.core.api.base import StrictSerializer


class EgpField(serializers.CharField):
    """Takes '850.00', gives piasters. Anything else is a 400, a JSON number included."""

    def to_internal_value(self, data):
        # parse_egp refuses a non-string too, with the same code as any other bad amount, so a
        # JSON number is not a different kind of error from "8.5.0" (MONEY-RULES 1).
        return parse_egp(data, field=self.field_name or "amount")


class LineSerializer(StrictSerializer):
    procedure = serializers.IntegerField()
    quantity = serializers.IntegerField(default=1)
    tooth = serializers.CharField(required=False, allow_blank=True, default="", max_length=4)
    doctor = serializers.IntegerField(required=False, allow_null=True, default=None)
    discount = EgpField(required=False, default=0)
    discount_reason = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=300
    )


class InvoiceWriteSerializer(StrictSerializer):
    doctor = serializers.IntegerField()
    lines = LineSerializer(many=True)
    invoice_discount = EgpField(required=False, default=0)
    discount_reason = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=300
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)

    def line_inputs(self) -> list[LineIn]:
        return [
            LineIn(
                procedure_id=ln["procedure"],
                quantity=ln["quantity"],
                tooth=ln["tooth"],
                doctor_id=ln["doctor"],
                discount_pt=ln["discount"],
                discount_reason=ln["discount_reason"],
            )
            for ln in self.validated_data["lines"]
        ]


class InvoiceCreateSerializer(InvoiceWriteSerializer):
    patient = serializers.IntegerField()
    appointment = serializers.IntegerField(required=False, allow_null=True, default=None)


class PaymentCreateSerializer(StrictSerializer):
    method = serializers.ChoiceField(choices=PaymentMethod.values)
    amount = EgpField()
    reference = serializers.CharField(required=False, allow_blank=True, default="", max_length=80)
    payer_name = serializers.CharField(required=False, allow_blank=True, default="", max_length=120)
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)


class AdvanceCreateSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    method = serializers.ChoiceField(choices=PaymentMethod.values)
    amount = EgpField()
    reference = serializers.CharField(required=False, allow_blank=True, default="", max_length=80)
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)


class FromCompletedSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    entries = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


class RefundRequestCreateSerializer(StrictSerializer):
    payment = serializers.IntegerField(min_value=1)
    amount = EgpField()
    reason = serializers.CharField(max_length=300)


class RefundDecisionSerializer(StrictSerializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class RefundCancelSerializer(StrictSerializer):
    # Blank is a 400 from the service with its own code, so the screen can say why in words.
    note = serializers.CharField(max_length=300, allow_blank=True, default="")


class VoidSerializer(StrictSerializer):
    reason = serializers.CharField(max_length=300)


class PartSerializer(StrictSerializer):
    due_date = serializers.DateField()
    amount = EgpField()


class PlanSerializer(StrictSerializer):
    parts = PartSerializer(many=True)


class ShiftOpenSerializer(StrictSerializer):
    branch = serializers.IntegerField()
    opening_float = EgpField(required=False, default=0)
    # The counter this person is sitting at, when the branch runs counters. Optional: a branch with
    # none, or a person who does not sit at one, opens a shift without it.
    counter = serializers.IntegerField(required=False, allow_null=True)


class ShiftCloseSerializer(StrictSerializer):
    counted_cash = EgpField()
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    # Required only when the drawer still owes money and the owner or manager closes it anyway.
    override_reason = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=500
    )


class ShiftReviewSerializer(StrictSerializer):
    """A review confirms the close; the note is required when the cash did not match."""

    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


class ShiftListQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    state = serializers.ChoiceField(choices=["open", "pending", "reviewed"], required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=200, default=60)


class ProcedureCreateSerializer(StrictSerializer):
    code = serializers.CharField(max_length=30)
    name_ar = serializers.CharField(max_length=120)
    category = serializers.CharField(required=False, allow_blank=True, default="", max_length=60)


class PriceCreateSerializer(StrictSerializer):
    procedure = serializers.IntegerField()
    # Omitted or null writes the center row: the price a branch with no price of its own charges.
    branch = serializers.IntegerField(required=False, allow_null=True, default=None)
    grade = serializers.CharField(max_length=20)
    amount = EgpField()
    effective_from = serializers.DateField()


class PriceListQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField()
    grade = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    q = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    include_inactive = serializers.BooleanField(required=False, default=False)


class CatalogueQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField()
    doctor = serializers.IntegerField(required=False)  # without one, no price is shown
    patient = serializers.IntegerField(required=False)


class ListQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField(required=False)
    patient = serializers.IntegerField(required=False)
    shift = serializers.IntegerField(required=False)
    status = serializers.ChoiceField(choices=InvoiceStatus.values, required=False)
    # The unpaid-only list and the counter switcher (Youssef, 6 Dec).
    unpaid = serializers.BooleanField(required=False)
    counter = serializers.IntegerField(required=False)
    # 201 is one row more than a page: the list asks for it so a full page and a branch that
    # holds exactly a page can be told apart (Youssef, 6 Dec). Anything larger is refused, not
    # clamped, so a caller never believes it saw more than the server sent.
    limit = serializers.IntegerField(required=False, min_value=1, max_value=201, default=50)


def _iso(dt):
    return dt.isoformat() if dt else None


def stamp(obj) -> dict:
    """Who made this money record and when, and who touched it last and when (Youssef, 6 Dec).

    The rows already carry it (BaseModel); the screens could not see it. Every money row in the
    API answers these four keys, so no money record is anonymous on screen."""
    return {
        "created_by": None
        if obj.created_by_id is None
        else {"id": obj.created_by_id, "full_name": obj.created_by.full_name},
        "created_at": _iso(obj.created_at),
        "updated_by": None
        if obj.updated_by_id is None
        else {"id": obj.updated_by_id, "full_name": obj.updated_by.full_name},
        "updated_at": _iso(obj.updated_at),
    }


def payment_out(p: Payment) -> dict:
    return {
        "id": p.pk,
        "kind": p.kind,
        "method": p.method,
        "amount": fmt_egp(p.amount_pt),
        "reference": p.reference,
        "payer_name": p.payer_name,
        "note": p.note,
        "reason": p.reason,
        "refund_of": p.refund_of_id,
        "late_collection": p.late_collection,
        "received_at": _iso(p.received_at),
        "shift": p.shift_id,
        "cashier": {"id": p.created_by_id, "full_name": p.created_by.full_name}
        if p.created_by_id
        else None,
    } | stamp(p)


def invoice_row(inv: Invoice) -> dict:
    m = selectors.invoice_money(inv)
    # An approved refund nobody has paid yet is a promise the clinic made: it rides on the row so
    # the patient's money tab and the invoice list show it until it is paid or canceled (rule 39).
    promised = inv.refund_requests.filter(status="approved").order_by("decided_at", "pk").first()
    return {
        "id": inv.pk,
        "number": inv.number,
        "status": inv.status,
        "paid_state": m["paid_state"],
        "pending_refund": None
        if promised is None
        else {
            "id": promised.pk,
            "amount": fmt_egp(promised.amount_pt),
            "approved_at": _iso(promised.decided_at),
        },
        "invoice_date": inv.invoice_date.isoformat(),
        "branch": {"id": inv.branch_id, "code": inv.branch.code},
        "patient": {
            "id": inv.patient_id,
            "full_name": inv.patient.full_name,
            "file_number": inv.patient.file_number,
        },
        "doctor": {"id": inv.doctor_id, "full_name": inv.doctor.full_name},
        "payer_type": inv.payer_type,
        "company": None
        if inv.company_id is None
        else {"id": inv.company_id, "name": inv.company.name},
        "total": fmt_egp(m["total_pt"]),
        "paid": fmt_egp(m["paid_pt"]),
        "remaining": fmt_egp(m["remaining_pt"]),
        # The bill's counter, for the list's switcher: "كاونتر 1 · منى" (Youssef, 6 Dec).
        "counter": None
        if inv.shift_id is None or inv.shift.counter_id is None
        else {"id": inv.shift.counter_id, "name": inv.shift.counter.name_ar},
    } | stamp(inv)


def plan_out(inv: Invoice) -> dict | None:
    st = plan_status(inv)
    if st is None:
        return None
    return {
        "follow_up_date": _iso_date(st["follow_up_date"]),
        "needs_replan": st["needs_replan"],
        "uncovered_amount": fmt_egp(st["uncovered_pt"]),
        "overdue": st["overdue"],
        "overdue_amount": fmt_egp(st["overdue_pt"]),
        "parts": [
            {
                "position": p["position"],
                "due_date": p["due_date"].isoformat(),
                "amount": fmt_egp(p["amount_pt"]),
                "status": p["status"],
                "overdue": p["overdue"],
                "outstanding": fmt_egp(p["outstanding_pt"]),
            }
            for p in st["parts"]
        ],
    }


def _iso_date(d):
    return d.isoformat() if d else None


def refund_out(r) -> dict:
    """One refund request, as the desk and the reviewer read it (MONEY-RULES 39)."""
    return {
        "id": r.pk,
        "status": r.status,
        "amount": fmt_egp(r.amount_pt),
        "reason": r.reason,
        "branch": {"id": r.branch_id, "code": r.branch.code},
        "invoice": {"id": r.invoice_id, "number": r.invoice.number},
        "patient": {
            "id": r.invoice.patient_id,
            "full_name": r.invoice.patient.full_name,
            "file_number": r.invoice.patient.file_number,
        },
        "company": None
        if r.invoice.company_id is None
        else {"id": r.invoice.company_id, "name": r.invoice.company.name},
        "payment": {
            "id": r.payment_id,
            "method": r.payment.method,
            "amount": fmt_egp(r.payment.amount_pt),
            "reference": r.payment.reference,
            "received_at": _iso(r.payment.received_at),
            "late_collection": r.payment.late_collection,
        },
        "requested_by": {"id": r.requested_by_id, "full_name": r.requested_by.full_name},
        "requested_at": _iso(r.requested_at),
        "decided_by": None
        if r.decided_by_id is None
        else {"id": r.decided_by_id, "full_name": r.decided_by.full_name},
        "decided_at": _iso(r.decided_at),
        "decision_note": r.decision_note,
        "paid_payment": r.paid_payment_id,
        "paid_by": None
        if r.paid_by_id is None
        else {"id": r.paid_by_id, "full_name": r.paid_by.full_name},
        "paid_at": _iso(r.paid_at),
        "voucher_first_printed_at": _iso(r.voucher_first_printed_at),
        "voucher_first_printed_by": None
        if r.voucher_first_printed_by_id is None
        else {
            "id": r.voucher_first_printed_by_id,
            "full_name": r.voucher_first_printed_by.full_name,
        },
        "voucher_last_printed_at": _iso(r.voucher_last_printed_at),
        "voucher_last_printed_by": None
        if r.voucher_last_printed_by_id is None
        else {"id": r.voucher_last_printed_by_id, "full_name": r.voucher_last_printed_by.full_name},
        "voucher_print_count": r.voucher_print_count,
        "canceled_by": None
        if r.canceled_by_id is None
        else {"id": r.canceled_by_id, "full_name": r.canceled_by.full_name},
        "canceled_at": _iso(r.canceled_at),
        "cancel_note": r.cancel_note,
    } | stamp(r)


def invoice_out(inv: Invoice, user) -> dict:
    m = selectors.invoice_money(inv)
    lines = inv.lines.select_related("doctor").order_by("position")
    pays = inv.payments.select_related("created_by").order_by("received_at", "id")
    return invoice_row(inv) | {
        "appointment": inv.appointment_id,
        "medical_card_number": inv.medical_card_number,
        "shift": inv.shift_id,
        "notes": inv.notes,
        "discount_reason": inv.discount_reason,
        "void_reason": inv.void_reason,
        "issued_at": _iso(inv.issued_at),
        "lines": [
            {
                "id": ln.pk,
                "procedure": ln.procedure_id,
                "name_ar": ln.name_ar,
                "tooth": ln.tooth,
                "doctor": {"id": ln.doctor_id, "full_name": ln.doctor.full_name},
                "quantity": ln.quantity,
                "unit_price": fmt_egp(ln.unit_price_pt),
                "discount": fmt_egp(ln.discount_pt),
                "discount_reason": ln.discount_reason,
                # The printed line is the charged price, before its line discount: the lines
                # then sum to الإجمالي and الخصم carries every discount (rule 37). A reversal
                # prints its charge's price, so the two cancel exactly. "net" is what the data
                # carries (line_total), so the screen never does the subtraction itself.
                "total": fmt_egp(ln.quantity * ln.unit_price_pt),
                "net": fmt_egp(ln.total_pt),
                # An undo is a reversal line beside the charge, never an edit (rule 37): the
                # paper renders it negative, so the printed lines sum to the printed gross.
                "kind": ln.kind,
                "is_reversal": ln.kind == LineKind.REVERSAL,
            }
            for ln in lines
        ],
        "gross": fmt_egp(m["gross_pt"]),
        "discount": fmt_egp(m["discount_pt"]),
        "invoice_discount": fmt_egp(m["invoice_discount_pt"]),
        "credit": fmt_egp(m["credit_pt"]),
        # The credit this bill took from the patient, one row per application, so nobody has to
        # guess where the deduction came from (MONEY-RULES 37, Youssef 9 Dec).
        "credit_applied": fmt_egp(m["credit_applied_pt"]),
        "credit_uses": [
            {
                "id": u.pk,
                "amount": fmt_egp(u.amount_pt),
                "used_at": _iso(u.used_at),
                "from_invoice": {"id": u.credit.invoice_id, "number": u.credit.invoice.number},
            }
            for u in inv.credit_uses.filter(is_deleted=False)
            .select_related("credit__invoice")
            .order_by("used_at", "pk")
        ],
        "payments": [payment_out(p) for p in pays],
        "refund_requests": [
            refund_out(r)
            for r in inv.refund_requests.select_related(
                "payment", "requested_by", "decided_by", "paid_by", "canceled_by"
            ).order_by("-requested_at", "-pk")
        ],
        "installments": plan_out(inv),
        "patient_balance": fmt_egp(selectors.patient_balance_pt(user, inv.patient_id)),
    }


def shift_out(shift: Shift, totals: dict | None = None, user=None) -> dict:
    from apps.billing.services.shifts import can_override_close, shift_totals

    t = shift.totals or totals or shift_totals(shift)
    # Written key by key, with defaults: a shift closed before deposits were counted still renders
    # its own snapshot, with no deposits in it.
    by = {
        k: {
            "payments": fmt_egp(v.get("payments_pt", 0)),
            "refunds": fmt_egp(v.get("refunds_pt", 0)),
            "net": fmt_egp(v.get("net_pt", 0)),
            "deposits": fmt_egp(v.get("deposits_pt", 0)),
        }
        for k, v in t["by_method"].items()
    }
    return {
        "id": shift.pk,
        "branch": {"id": shift.branch_id, "code": shift.branch.code},
        "cashier": {"id": shift.user_id, "full_name": shift.user.full_name},
        "opened_at": _iso(shift.opened_at),
        "closed_at": _iso(shift.closed_at),
        "closed_by": (
            {"id": shift.closed_by_id, "full_name": shift.closed_by.full_name}
            if shift.closed_by_id
            else None
        ),
        "is_open": shift.closed_at is None,
        "opening_float": fmt_egp(shift.opening_float_pt),
        # A drawer with no counter in a branch that runs counters is why a cashier's money list
        # answers nothing: the screen says that instead of "the branch owes nothing"
        # (reviewer, 6 Dec). It is the state anyone mid-shift at deploy lands in.
        "needs_counter": shift.counter_id is None and branch_has_counters(shift.branch_id),
        "counter": (
            {"id": shift.counter_id, "name": shift.counter.name_ar} if shift.counter_id else None
        ),
        "cash_collected": fmt_egp(t["cash_collected_pt"]),
        "cash_refunded": fmt_egp(t["cash_refunded_pt"]),
        # Deposits taken in this shift: their cash is in this drawer (MONEY-RULES 16, 31). Read with
        # a default so a shift closed before they were counted still renders its own snapshot.
        "cash_deposits": fmt_egp(t.get("cash_deposits_pt", 0)),
        # Whether this reader may close it while it still owes money (Youssef, 6 Dec).
        "can_override_close": can_override_close(user) if user is not None else None,
        # Who opened the drawer and who touched it last, with the times (MONEY-RULES 40).
        **stamp(shift),
        "deposits": {
            "count": t.get("deposits_count", 0),
            "total": fmt_egp(t.get("deposits_pt", 0)),
        },
        "expected_cash": fmt_egp(t["expected_cash_pt"]),
        "counted_cash": fmt_egp(shift.counted_cash_pt)
        if shift.counted_cash_pt is not None
        else None,
        "variance": fmt_egp(shift.variance_pt) if shift.variance_pt is not None else None,
        "by_method": by,
        "late_collections": {
            "count": t["late_collections"]["count"],
            "total": fmt_egp(t["late_collections"]["total_pt"]),
        },
        "late_refunds": {
            "count": t["late_refunds"]["count"],
            "total": fmt_egp(t["late_refunds"]["total_pt"]),
        },
        "invoices_issued": t["invoices_issued"],
        "invoices_void": t["invoices_void"],
        "drafts": t["drafts"],
        "note": shift.note,
        "business_date": shift.opened_at.astimezone(CAIRO).date().isoformat(),
        "review_state": (
            "open"
            if shift.closed_at is None
            else "reviewed"
            if shift.reviewed_at is not None
            else "pending"
        ),
        "reviewed_by": shift.reviewed_by.full_name if shift.reviewed_by_id else None,
        "reviewed_at": _iso(shift.reviewed_at),
        "review_note": shift.review_note,
    }


def _remaining_after(patient_id: int, payment: Payment | None) -> str | None:
    """What was left on the patient right after that payment, or None when there is no payment."""
    if payment is None:
        return None
    balance = balance_after_payment(patient_id, payment.pk)
    return None if balance is None else fmt_egp(balance)


def receipt_out(inv: Invoice, payment: Payment | None, user) -> dict:
    """What the 80 mm receipt prints. Server numbers only (MONEY-RULES 22).

    A refund prints its own paper - the voucher the patient signs for receiving the money - so it
    carries who approved it and when (rule 39).

    Two figures of "remaining" are not interchangeable here. `remaining` is the bill's own, as of
    now. `remaining_after` is what the patient owed right after this payment, read off the
    statement's own running balance, so the paper says what happened then and does not change
    under the patient as more money lands (Main, 7 Dec).
    """
    m = selectors.invoice_money(inv)
    as_of = bill_as_of(payment) if payment is not None else None
    approval = None
    if payment is not None and payment.kind == PaymentKind.REFUND:
        approval = (
            RefundRequest.objects.select_related("decided_by").filter(paid_payment=payment).first()
        )
    when = (payment.received_at if payment else inv.issued_at or inv.created_at).astimezone(CAIRO)
    return {
        "clinic": {
            "name_ar": inv.branch.center.name_ar,
            "name_en": inv.branch.center.name_en,
            "branch_ar": inv.branch.name_ar,
            "branch_code": inv.branch.code,
        },
        "title": "إيصال استرداد"
        if payment and payment.kind == PaymentKind.REFUND
        else "إيصال تحصيل",
        "number": inv.number,
        "barcode": inv.number,
        "status": inv.status,
        "printed_for": when.isoformat(),
        "patient": {"full_name": inv.patient.full_name, "file_number": inv.patient.file_number},
        "payer": None
        if inv.company_id is None
        else {"company": inv.company.name, "medical_card_number": inv.medical_card_number},
        "lines": [
            {
                "name_ar": ln.name_ar,
                "tooth": ln.tooth,
                "quantity": ln.quantity,
                "unit_price": fmt_egp(ln.unit_price_pt),
                "discount": fmt_egp(ln.discount_pt),
                # Charged price before the line discount, so the lines sum to الإجمالي.
                "total": fmt_egp(ln.quantity * ln.unit_price_pt),
                "kind": ln.kind,
                "is_reversal": ln.kind == LineKind.REVERSAL,
            }
            # Only the lines that existed when this payment was taken: an undo adds a reversal
            # line later, and a reprint must not carry a line the patient never saw (reviewer,
            # 7 Dec).
            for ln in (
                inv.lines.order_by("position")
                if payment is None
                else inv.lines.filter(created_at__lte=payment.received_at).order_by("position")
            )
        ],
        # Every figure on the paper is as of the payment, not as of now: the bill as it stood when
        # the money was taken, and what was left on it and on the patient after. A receipt that
        # grew as more money landed was the defect (Main, 7 Dec).
        "gross": fmt_egp(as_of["gross_pt"]) if as_of else fmt_egp(m["gross_pt"]),
        "discount": fmt_egp(as_of["discount_pt"]) if as_of else fmt_egp(m["discount_pt"]),
        "total": fmt_egp(as_of["total_pt"]) if as_of else fmt_egp(m["total_pt"]),
        # The bill's own figures as of now stay in the payload for the screens that ask for them;
        # the paper prints none of them (see the as-of keys below and Receipt.tsx).
        "paid": fmt_egp(m["paid_pt"]),
        "credit": fmt_egp(m["credit_pt"]),
        "remaining": fmt_egp(m["remaining_pt"]),
        "bill_remaining_after": None if as_of is None else fmt_egp(as_of["remaining_pt"]),
        "remaining_after": _remaining_after(inv.patient_id, payment),
        # The drawer the money landed in: the shift, its cashier and its counter. Printed on the
        # paper so a payment can be traced to the drawer it went into (Youssef, 7 Dec).
        "drawer": None if payment is None else drawer_block(payment),
        "payment": None
        if payment is None
        else {
            "kind": payment.kind,
            "method": payment.method,
            "amount": fmt_egp(payment.amount_pt),
            "reference": payment.reference,
            "payer_name": payment.payer_name,
            "late_collection": payment.late_collection,
            "cashier": payment.created_by.full_name if payment.created_by_id else "",
            "approved_by": (
                approval.decided_by.full_name
                if approval is not None and approval.decided_by_id
                else ""
            ),
            "approved_at": _iso(approval.decided_at) if approval is not None else None,
            "voucher": payment.kind == PaymentKind.REFUND,
        },
    }


def bill_paper_out(paper: dict) -> dict:
    """The bill's own paper, money as strings: the figures that are the bill's own are as of its
    issue, and the one that is current says so."""
    return {
        **{k: v for k, v in paper.items() if not k.endswith("_pt")},
        "lines": [
            {
                **{k: v for k, v in line.items() if not k.endswith("_pt")},
                "unit_price": fmt_egp(line["unit_price_pt"]),
                "discount": fmt_egp(line["discount_pt"]),
                "total": fmt_egp(line["total_pt"]),
            }
            for line in paper["lines"]
        ],
        "payments": [
            {
                **{k: v for k, v in pay.items() if not k.endswith("_pt")},
                "amount": fmt_egp(pay["amount_pt"]),
            }
            for pay in paper["payments"]
        ],
        "gross": fmt_egp(paper["gross_pt"]),
        "line_discount": fmt_egp(paper["line_discount_pt"]),
        "invoice_discount": fmt_egp(paper["invoice_discount_pt"]),
        "total": fmt_egp(paper["total_pt"]),
        "paid": fmt_egp(paper["paid_pt"]),
        "credit": fmt_egp(paper["credit_pt"]),
        "cancelled": fmt_egp(paper["cancelled_pt"]),
        "remaining_now": fmt_egp(paper["remaining_now_pt"]),
    }


def advance_out(adv) -> dict:
    left = advance_remaining_pt(adv)
    return {
        "id": adv.pk,
        "patient": adv.patient_id,
        "patient_name": adv.patient.full_name,
        "method": adv.method,
        "amount": fmt_egp(adv.amount_pt),
        "reference": adv.reference,
        "note": adv.note,
        "received_at": adv.received_at.isoformat(),
        "applied": fmt_egp(adv.amount_pt - left),
        "left": fmt_egp(left),
        **stamp(adv),
        "invoices": [
            {"invoice": u.invoice_id, "amount": fmt_egp(u.amount_pt)}
            for u in adv.uses.filter(is_deleted=False).order_by("pk")
        ],
    }


def billable_row(entry) -> dict:
    """One completed procedure the patient still owes for."""
    return {
        "id": entry.pk,
        "tooth": entry.tooth,
        "dentition": entry.dentition,
        "procedure_type": entry.procedure_type.code,
        "name_ar": entry.procedure_type.name_ar,
        "completed_at": entry.updated_at.isoformat(),
        # The frozen total plus a decision that landed later, as the card reads it.
        "gross": fmt_egp(gross_pt(entry)),
        # The frozen snapshot plus a decision that landed later, as the invoice reads it.
        "company_share": fmt_egp(company_share_pt(entry)),
        "patient_share": fmt_egp(patient_share_pt(entry)),
    }
