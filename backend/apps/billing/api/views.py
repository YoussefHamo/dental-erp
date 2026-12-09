from __future__ import annotations

from datetime import datetime, time, timedelta

from django.db.models import F, Q
from rest_framework import status
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.appointments.services.schedule import CAIRO  # noqa: F401
from apps.billing import selectors
from apps.billing.api import serializers as s
from apps.billing.models import DoctorGrade, InvoiceStatus, Procedure, RefundStatus, Shift
from apps.billing.money import fmt_egp
from apps.billing.services import (
    advances,
    completed,
    installments,
    invoices,
    payments,
    pricing,
    refunds,
    shifts,
    statement,
)
from apps.billing.services.common import branch_has_counters, today_cairo
from apps.core.api.exception_handler import client_ip
from apps.core.errors import InvariantViolation, NotFoundInBranch
from apps.core.models import Branch
from apps.core.params import int_query
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P, RoleCode
from apps.patients.services.patients import get_patient_for_user


def _invoice(request, pk):
    inv = selectors.invoices_for_user(request.user).filter(pk=pk).first()
    if inv is None:
        raise NotFoundInBranch("Not found.")
    return inv


def _out(request, pk):
    return Response(s.invoice_out(_invoice(request, pk), request.user))


class CatalogueView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}
    serializer_class = s.CatalogueQuerySerializer

    def get(self, request):
        q = s.CatalogueQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        from apps.core.selectors import allowed_branch_ids

        if q.validated_data["branch"] not in allowed_branch_ids(request.user):
            raise NotFoundInBranch("Not found.")
        company = None
        if q.validated_data.get("patient") is not None:
            from apps.patients.selectors import patients_for_user

            patient = patients_for_user(request.user).filter(pk=q.validated_data["patient"]).first()
            if patient is None:
                raise NotFoundInBranch("Not found.")
            company = patient.company
        rows = selectors.catalogue(
            request.user,
            q.validated_data["branch"],
            q.validated_data.get("doctor"),
            today_cairo(),
            company,
        )
        for r in rows:
            pt = r.pop("unit_price_pt")
            r["unit_price"] = None if pt is None else fmt_egp(pt)
            # Same field name the price list uses, so a screen reads one label for "where this
            # number came from": this branch's own row, or the center row it inherits.
            r["source"] = r.pop("price_source")
        return Response(rows)


class ProcedureCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.PRICING_MANAGE}
    serializer_class = s.ProcedureCreateSerializer

    def post(self, request):
        d = s.ProcedureCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        proc = pricing.create_procedure(
            user=request.user, ip=client_ip(request), **d.validated_data
        )
        return Response({"id": proc.pk, "code": proc.code, "name_ar": proc.name_ar}, status=201)


class PriceCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.PRICING_MANAGE, "GET": P.PRICING_READ}
    serializer_class = s.PriceCreateSerializer

    def get(self, request):
        """The price book for one branch: every service and grade with the price that applies
        today, and whether that number is the branch's own or the center price it inherits."""
        from apps.core.selectors import allowed_branch_ids

        q = s.PriceListQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        branch_id = q.validated_data["branch"]
        if branch_id not in allowed_branch_ids(request.user):
            raise NotFoundInBranch("Not found.")
        branch = Branch.objects.filter(pk=branch_id).first()
        if branch is None:
            raise NotFoundInBranch("Not found.")
        grades = list(DoctorGrade.objects.order_by("sort", "code"))
        if q.validated_data.get("grade"):
            grades = [g for g in grades if g.code == q.validated_data["grade"]]
            if not grades:
                raise NotFoundInBranch("Not found.")
        procedures = Procedure.objects.all()
        if not q.validated_data["include_inactive"]:
            procedures = procedures.filter(is_active=True)
        needle = q.validated_data["q"].strip()
        if needle:
            procedures = procedures.filter(
                Q(name_ar__icontains=needle)
                | Q(code__icontains=needle)
                | Q(category__icontains=needle)
            )
        procedures = procedures.order_by("category", "name_ar")
        plan = pricing.price_plan(branch_id, today_cairo())
        rows = []
        for proc in procedures:
            for grade in grades:
                slot = plan.get((proc.pk, grade.pk), {"current": None, "pending": None})
                row, queued = slot["current"], slot["pending"]
                rows.append(
                    {
                        "procedure": proc.pk,
                        "code": proc.code,
                        "name_ar": proc.name_ar,
                        "category": proc.category,
                        "is_active": proc.is_active,
                        "grade": grade.code,
                        "amount": None if row is None else fmt_egp(row.amount_pt),
                        "effective_from": None if row is None else row.effective_from.isoformat(),
                        # "branch": this branch's own row. "center": the row it inherits.
                        "source": None
                        if row is None
                        else ("branch" if row.branch_id else "center"),
                        # A change dated after today, so a queued price is never invisible.
                        "pending": None
                        if queued is None
                        else {
                            "amount": fmt_egp(queued.amount_pt),
                            "effective_from": queued.effective_from.isoformat(),
                            "source": "branch" if queued.branch_id else "center",
                        },
                    }
                )
        return Response(
            {
                "branch": {"id": branch.pk, "code": branch.code, "name_ar": branch.name_ar},
                "grades": [{"code": g.code, "name_ar": g.name_ar} for g in grades],
                "rows": rows,
            }
        )

    def post(self, request):
        d = s.PriceCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        price = pricing.add_price(
            user=request.user,
            procedure_id=v["procedure"],
            branch_id=v["branch"],
            grade_code=v["grade"],
            amount_pt=v["amount"],
            effective_from=v["effective_from"],
            ip=client_ip(request),
        )
        return Response({"id": price.pk, "amount": fmt_egp(price.amount_pt)}, status=201)


class InvoiceListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ, "POST": P.INVOICES_WRITE}
    serializer_class = s.InvoiceCreateSerializer

    def get(self, request):
        q = s.ListQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        v = q.validated_data
        # A patient asked for is the patient's own file: whole, because the balance beside it is
        # whole. Without one this is a money list and follows MONEY-RULES 38.
        if "patient" in v:
            qs = selectors.invoices_for_user(request.user).filter(patient_id=v["patient"])
        else:
            qs = selectors.invoices_in_money_scope(request.user)
        if "branch" in v:
            qs = qs.filter(branch_id=v["branch"])
        if "status" in v:
            qs = qs.filter(status=v["status"])
        if "shift" in v:
            qs = qs.filter(shift_id=v["shift"])
        if v.get("unpaid"):
            # The same arithmetic as the printed row (`paid`), so the filter and the row agree.
            qs = qs.annotate(received_pt=selectors._received_pt()).filter(
                status=InvoiceStatus.ISSUED, total_pt__gt=F("received_pt")
            )
        counter_id = v.get("counter")
        # A patient's own file is not a money list. It is whole whatever drawer the cashier is
        # sitting at, and whether they are sitting at one at all (MONEY-RULES 38, rule 32): the pin
        # below answers a money list, and applying it here told the desk a patient had no bills at
        # all between shifts, beside a balance that counted every one of them.
        if "patient" not in v and selectors.scoped_to_own_shifts(request.user):
            # A cashier's list is their own counter: whatever counter the screen asked for, the
            # answer is the one their open shift sits at (MONEY-RULES 38) - for that shift's own
            # branch. No open shift answers nothing, and so does a drawer with no counter in a
            # branch that keeps counters: the bills of another drawer are not theirs to see.
            own = (
                Shift.objects.filter(user=request.user, closed_at__isnull=True)
                .order_by("-opened_at", "-pk")
                .first()
            )
            if own is None:
                return Response([])
            elsewhere = "branch" in v and v["branch"] != own.branch_id
            if elsewhere:
                # Asking for another branch's bills is not asking about this drawer. The pin is
                # this person's own counter and it never reaches across branches: a cashier who
                # also works another branch was getting an empty answer for it (reviewer, 6 Dec).
                counter_id = v.get("counter")
            else:
                counter_id = own.counter_id
                if counter_id is None and branch_has_counters(own.branch_id):
                    # A drawer with no counter in a branch that keeps counters: close it and
                    # reopen with one (the shift says needs_counter). Until then it answers
                    # nothing, because the bills of another drawer are not theirs to see
                    # (MONEY-RULES 38). A branch that keeps no counters has a single drawer and
                    # keeps the scope it always had.
                    return Response([])
        if counter_id is not None:
            # A bill with no drawer yet belongs to the branch, so the drawer that has to
            # collect it must still see it here (Youssef, 6 Dec).
            qs = qs.filter(Q(shift__counter_id=counter_id) | Q(shift__isnull=True))
        return Response([s.invoice_row(i) for i in qs[: v["limit"]]])

    def post(self, request):
        d = s.InvoiceCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        patient = get_patient_for_user(request.user, v["patient"])
        inv = invoices.create_draft(
            user=request.user,
            patient=patient,
            doctor_id=v["doctor"],
            lines=d.line_inputs(),
            invoice_discount_pt=v["invoice_discount"],
            discount_reason=v["discount_reason"],
            notes=v["notes"],
            appointment_id=v["appointment"],
            ip=client_ip(request),
        )
        return Response(s.invoice_out(_invoice(request, inv.pk), request.user), status=201)


class InvoiceDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ, "PUT": P.INVOICES_WRITE, "DELETE": P.INVOICES_WRITE}
    serializer_class = s.InvoiceWriteSerializer

    def get(self, request, pk):
        return _out(request, pk)

    def put(self, request, pk):
        d = s.InvoiceWriteSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        invoices.update_draft(
            user=request.user,
            invoice_id=pk,
            doctor_id=v["doctor"],
            lines=d.line_inputs(),
            invoice_discount_pt=v["invoice_discount"],
            discount_reason=v["discount_reason"],
            notes=v["notes"],
            ip=client_ip(request),
        )
        return _out(request, pk)

    def delete(self, request, pk):
        invoices.delete_draft(user=request.user, invoice_id=pk, ip=client_ip(request))
        return Response(status=204)


class InvoiceIssueView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.INVOICES_WRITE}
    serializer_class = s.VoidSerializer

    def post(self, request, pk):
        invoices.issue(user=request.user, invoice_id=pk, ip=client_ip(request))
        return _out(request, pk)


class InvoiceVoidView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.INVOICES_VOID}
    serializer_class = s.VoidSerializer

    def post(self, request, pk):
        d = s.VoidSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        invoices.void(
            user=request.user,
            invoice_id=pk,
            reason=d.validated_data["reason"],
            ip=client_ip(request),
        )
        return _out(request, pk)


class InvoicePaymentView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.PAYMENTS_TAKE}
    serializer_class = s.PaymentCreateSerializer

    def post(self, request, pk):
        d = s.PaymentCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        payments.take_payment(
            user=request.user,
            invoice_id=pk,
            method=v["method"],
            amount_pt=v["amount"],
            reference=v["reference"],
            payer_name=v["payer_name"],
            note=v["note"],
            ip=client_ip(request),
        )
        return Response(s.invoice_out(_invoice(request, pk), request.user), status=201)


class InvoiceInstallmentsView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"PUT": P.INSTALLMENTS_MANAGE}
    serializer_class = s.PlanSerializer

    def put(self, request, pk):
        d = s.PlanSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        parts = [(p["due_date"], p["amount"]) for p in d.validated_data["parts"]]
        installments.set_plan(user=request.user, invoice_id=pk, parts=parts, ip=client_ip(request))
        return _out(request, pk)


class RefundRequestListView(GenericAPIView):
    """The refund queue: what waits on the reviewer, and what waits on the desk to be paid out."""

    permission_classes = [RolePermission]
    permission_map = {"GET": (P.PAYMENTS_REFUND_APPROVE, P.PAYMENTS_REFUND_EXECUTE)}
    serializer_class = s.RefundRequestCreateSerializer

    def get(self, request):
        rows = selectors.refund_requests_for_user(request.user)
        status = request.query_params.get("status")
        if status in RefundStatus.values:
            rows = rows.filter(status=status)
        elif not status:
            rows = rows.filter(status__in=(RefundStatus.REQUESTED, RefundStatus.APPROVED))
        patient = request.query_params.get("patient")
        if patient and patient.isdigit():
            rows = rows.filter(invoice__patient_id=int(patient))
        invoice = request.query_params.get("invoice")
        if invoice and invoice.isdigit():
            rows = rows.filter(invoice_id=int(invoice))
        if request.query_params.get("mine") == "1":
            rows = rows.filter(requested_by=request.user)
        perms = (
            request.user.permission_codes() if hasattr(request.user, "permission_codes") else set()
        )
        out = []
        for row in rows[:200]:
            body = s.refund_out(row)
            body["can_decide"] = (
                request.user.has_permission_code(P.PAYMENTS_REFUND_APPROVE)
                and row.status == RefundStatus.REQUESTED
                and row.requested_by_id != request.user.pk
            )
            body["can_execute"] = (
                request.user.has_permission_code(P.PAYMENTS_REFUND_EXECUTE)
                and row.status == RefundStatus.APPROVED
                and row.decided_by_id != request.user.pk
            )
            body["can_cancel"] = row.status in (
                RefundStatus.REQUESTED,
                RefundStatus.APPROVED,
            ) and request.user.role.code in (RoleCode.BRANCH_MANAGER, RoleCode.OWNER)
            out.append(body)
        del perms
        return Response({"results": out})


class RefundRequestCreateView(GenericAPIView):
    """The desk asks for money back. It moves nothing: the reviewer answers first."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.PAYMENTS_REFUND_REQUEST}
    serializer_class = s.RefundRequestCreateSerializer

    def post(self, request):
        d = s.RefundRequestCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        row = refunds.request_refund(
            user=request.user,
            payment_id=d.validated_data["payment"],
            amount_pt=d.validated_data["amount"],
            reason=d.validated_data["reason"],
            ip=client_ip(request),
        )
        row = selectors.refund_requests_for_user(request.user).get(pk=row.pk)
        return Response(s.refund_out(row), status=201)


class RefundDecideView(GenericAPIView):
    """مراجع الشركات approves or refuses. He approves an amount, and it stays that amount."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.PAYMENTS_REFUND_APPROVE}
    serializer_class = s.RefundDecisionSerializer

    def post(self, request, pk):
        d = s.RefundDecisionSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        row = refunds.request_for_user(request.user, pk)
        if d.validated_data["decision"] == "approve":
            row = refunds.approve_refund(
                user=request.user,
                request_id=row.pk,
                note=d.validated_data.get("note", ""),
                ip=client_ip(request),
            )
        else:
            row = refunds.reject_refund(
                user=request.user,
                request_id=row.pk,
                note=d.validated_data.get("note", ""),
                ip=client_ip(request),
            )
        return Response(s.refund_out(refunds.request_for_user(request.user, row.pk)))


class RefundExecuteView(GenericAPIView):
    """The desk pays it out, in the payer's own open shift, and the paper comes out signed."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.PAYMENTS_REFUND_EXECUTE}
    serializer_class = s.RefundCancelSerializer

    def post(self, request, pk):
        row = refunds.execute_refund(user=request.user, request_id=pk, ip=client_ip(request))
        return Response(s.refund_out(refunds.request_for_user(request.user, row.pk)))


class RefundCancelView(GenericAPIView):
    """The valve: a promise nobody collected, taken back by the manager with a reason."""

    permission_classes = [RolePermission]
    permission_map = {"POST": (P.PAYMENTS_REFUND_REQUEST, P.PAYMENTS_REFUND_APPROVE)}
    serializer_class = s.RefundCancelSerializer

    def post(self, request, pk):
        d = s.RefundCancelSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        row = refunds.cancel_refund(
            user=request.user, request_id=pk, note=d.validated_data["note"], ip=client_ip(request)
        )
        return Response(s.refund_out(refunds.request_for_user(request.user, row.pk)))


class RefundVoucherView(GenericAPIView):
    """The signed voucher is the record; this says the paper came out, and how many times."""

    permission_classes = [RolePermission]
    permission_map = {"POST": (P.PAYMENTS_REFUND_EXECUTE, P.PAYMENTS_REFUND_REQUEST)}
    serializer_class = s.RefundCancelSerializer

    def post(self, request, pk):
        row = refunds.mark_voucher_printed(user=request.user, request_id=pk, ip=client_ip(request))
        return Response(s.refund_out(refunds.request_for_user(request.user, row.pk)))


class ReceiptView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}
    serializer_class = s.RefundRequestCreateSerializer

    def get(self, request, pk):
        inv = _invoice(request, pk)
        pay_id = request.query_params.get("payment")
        pay = None
        if pay_id and pay_id.isdigit():
            pay = (
                selectors.payments_for_user(request.user)
                .select_related("shift__user", "shift__counter")
                .filter(pk=int(pay_id), invoice=inv)
                .first()
            )
            if pay is None:
                raise NotFoundInBranch("Not found.")
        elif inv.status == InvoiceStatus.DRAFT:
            raise InvariantViolation("A draft has no receipt yet.", code="invoice_not_issued")
        else:
            pay = (
                inv.payments.select_related("created_by", "shift__user", "shift__counter")
                .order_by("-received_at", "-id")
                .first()
            )
        if pay is None or pay.amount_pt <= 0:
            # A collection receipt prints a payment. The screen refuses to show one without it;
            # the server refuses to hand one out, so the rule cannot be bypassed (reviewer, 5 Dec).
            raise InvariantViolation(
                "مفيش دفعة في الفاتورة دي، فمفيش إيصال يطبع.",
                code="no_payment_to_print",
            )
        return Response(s.receipt_out(inv, pay, request.user))


class InvoiceBillView(GenericAPIView):
    """One bill's own paper, built from the ledger rather than from a stored document.

    The bill's own figures are as of its issue and never move; what has been paid against it is
    every payment on it, with the drawer and the day; what is left is current, and the paper says
    so (Main, 8 Dec).
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}

    def get(self, request, pk):
        inv = _invoice(request, pk)
        return Response(s.bill_paper_out(statement.bill_paper(inv.patient_id, inv.pk)))


class ShiftListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.SHIFTS_MANAGE, "POST": P.SHIFTS_MANAGE}
    serializer_class = s.ShiftOpenSerializer

    def get(self, request):
        """Own shifts; a reviewer sees the branch's (MONEY-RULES 18)."""
        q = s.ShiftListQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        v = q.validated_data
        # Own shifts; a reviewer sees the branch's, and the money capability narrows either one
        # (MONEY-RULES 18, 38). The selector owns that rule.
        qs = selectors.shifts_for_user(request.user)
        if "branch" in v:
            qs = qs.filter(branch_id=v["branch"])
        # Every pending shift in scope, whatever the window: the badge must be clearable.
        pending_all = qs.filter(closed_at__isnull=False, reviewed_at__isnull=True).count()
        # The business date is the Cairo day the drawer opened, not the UTC one.
        if "date_from" in v:
            start = datetime.combine(v["date_from"], time.min, tzinfo=CAIRO)
            qs = qs.filter(opened_at__gte=start)
        if "date_to" in v:
            end = datetime.combine(v["date_to"] + timedelta(days=1), time.min, tzinfo=CAIRO)
            qs = qs.filter(opened_at__lt=end)
        if v.get("state") == "open":
            qs = qs.filter(closed_at__isnull=True)
        elif v.get("state") == "pending":
            qs = qs.filter(closed_at__isnull=False, reviewed_at__isnull=True)
        elif v.get("state") == "reviewed":
            qs = qs.filter(reviewed_at__isnull=False)
        in_range = qs.filter(closed_at__isnull=False, reviewed_at__isnull=True).count()
        return Response(
            {
                "results": [s.shift_out(x, user=request.user) for x in qs[: v["limit"]]],
                "unreviewed": pending_all,
                "unreviewed_in_range": in_range,
            }
        )

    def post(self, request):
        d = s.ShiftOpenSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        shift = shifts.open_shift(
            user=request.user,
            branch_id=d.validated_data["branch"],
            opening_float_pt=d.validated_data["opening_float"],
            counter_id=d.validated_data.get("counter"),
            ip=client_ip(request),
        )
        return Response(
            s.shift_out(
                selectors.shifts_for_user(request.user).get(pk=shift.pk), user=request.user
            ),
            status=201,
        )


class ShiftCurrentView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.SHIFTS_MANAGE}
    serializer_class = s.ShiftOpenSerializer

    def get(self, request):
        qs = selectors.shifts_for_user(request.user).filter(
            user=request.user, closed_at__isnull=True
        )
        branch = request.query_params.get("branch")
        if branch and branch.isdigit():
            qs = qs.filter(branch_id=int(branch))
        shift = qs.first()
        if shift is None:
            # "No open shift" is an answer, not a failure, and 204 is the shape the client
            # tolerates. A 200 with no body makes the browser's res.json() throw, and the screen
            # then tells the cashier it could not tell whether a shift is open - after every close,
            # which is exactly when she needs to open the next one.
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(s.shift_out(shift, user=request.user))


class ShiftDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.SHIFTS_MANAGE}
    serializer_class = s.ShiftOpenSerializer

    def get(self, request, pk):
        # The selector decides whose drawers this person sees (MONEY-RULES 18, 38).
        shift = selectors.shifts_for_user(request.user).filter(pk=pk).first()
        if shift is None:
            raise NotFoundInBranch("Not found.")
        return Response(s.shift_out(shift, user=request.user))


class ShiftCloseView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.SHIFTS_MANAGE}
    serializer_class = s.ShiftCloseSerializer

    def post(self, request, pk):
        d = s.ShiftCloseSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        shifts.close_shift(
            user=request.user,
            shift_id=pk,
            counted_cash_pt=d.validated_data["counted_cash"],
            note=d.validated_data["note"],
            override_reason=d.validated_data["override_reason"],
            ip=client_ip(request),
        )
        return Response(
            s.shift_out(selectors.shifts_for_user(request.user).get(pk=pk), user=request.user)
        )


class ShiftReviewView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.SHIFTS_REVIEW}
    serializer_class = s.ShiftReviewSerializer

    def post(self, request, pk):
        d = s.ShiftReviewSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        shifts.review_shift(
            user=request.user,
            shift_id=pk,
            note=d.validated_data["note"],
            ip=client_ip(request),
        )
        return Response(
            s.shift_out(selectors.shifts_for_user(request.user).get(pk=pk), user=request.user)
        )


class PatientBillableView(GenericAPIView):
    """The completed procedures of one patient that no invoice has billed yet."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}
    serializer_class = s.ShiftCloseSerializer

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        entries = completed.billable_entries(patient)
        return Response([s.billable_row(e) for e in entries])


class InvoiceFromCompletedView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.INVOICES_WRITE}
    serializer_class = s.FromCompletedSerializer

    def post(self, request):
        d = s.FromCompletedSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        patient = get_patient_for_user(request.user, v["patient"])
        inv = completed.create_draft_from_entries(
            user=request.user,
            patient=patient,
            entry_ids=v["entries"],
            notes=v["notes"],
            ip=client_ip(request),
        )
        return Response(s.invoice_out(_invoice(request, inv.pk), request.user), status=201)


class AdvanceListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ, "POST": P.INVOICES_WRITE}
    serializer_class = s.AdvanceCreateSerializer

    def get(self, request):
        qs = advances.advances_for_user(request.user)
        patient = int_query(request, "patient", "bad_patient_id")
        if patient is not None:
            qs = qs.filter(patient_id=patient)
        return Response([s.advance_out(a) for a in qs[:100]])

    def post(self, request):
        d = s.AdvanceCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        patient = get_patient_for_user(request.user, v["patient"])
        adv = advances.take_advance(
            user=request.user,
            patient=patient,
            method=v["method"],
            amount_pt=v["amount"],
            reference=v["reference"],
            note=v["note"],
            ip=client_ip(request),
        )
        return Response(s.advance_out(adv), status=201)


class PatientBalanceView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}
    serializer_class = s.ShiftCloseSerializer

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        return Response(
            {
                "patient": patient.pk,
                "balance": fmt_egp(selectors.patient_balance_pt(request.user, patient.pk)),
            }
        )


class PatientStatementView(GenericAPIView):
    """The patient's statement: his own money, oldest first, with the balance after every row.

    The patient's side only (Youssef, 7 Dec): what he owes, what he paid, what is left. The
    company's share and what the company owes are not here.
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.INVOICES_READ}

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        data = statement.patient_statement(patient.pk)
        totals = data["totals"]
        return Response(
            {
                "patient": patient.pk,
                "patient_name": patient.full_name,
                "rows": [
                    {
                        "date": row["date"],
                        "kind": row["kind"],
                        "label": row["label"],
                        "reference": row["reference"],
                        "amount": fmt_egp(row["amount_pt"]),
                        "counts": row["counts"],
                        "balance": fmt_egp(row["balance_pt"]),
                        # A payment and a refund name their own record and the drawer it landed
                        # in, so the row can print a receipt for that one payment.
                        "payment_id": row["payment_id"],
                        "invoice_id": row["invoice_id"],
                        "shift": row["shift"],
                    }
                    for row in data["rows"]
                ],
                "totals": {
                    "charged": fmt_egp(totals["charged_pt"]),
                    "paid": fmt_egp(totals["paid_pt"]),
                    "remaining": fmt_egp(totals["remaining_pt"]),
                },
            }
        )


class GradeListView(GenericAPIView):
    """The doctor grades, for the staff screen's grade picker (spec 04: prices by grade)."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.PRICING_READ}

    def get(self, request):
        return Response(
            [
                {"code": g.code, "name_ar": g.name_ar}
                for g in DoctorGrade.objects.order_by("sort", "code")
            ]
        )
