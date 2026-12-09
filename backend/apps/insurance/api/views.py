from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.billing import selectors as billing_selectors
from apps.billing.money import fmt_egp, parse_egp
from apps.billing.services import pricing
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.params import int_query
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.insurance import selectors
from apps.insurance.api import serializers as s
from apps.insurance.api.serializers import percent_to_bp
from apps.insurance.models import ApprovalRequest
from apps.insurance.services import approvals as approval_service
from apps.insurance.services import claims as claim_service
from apps.insurance.services import companies as service


def _may_see_all(user) -> bool:
    return user.has_permission_code(P.COMPANIES_READ)


class CompanyListCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    # Reception only has "pick": the same URL then answers with active companies, name only.
    permission_map = {"GET": P.COMPANIES_PICK, "POST": P.COMPANIES_MANAGE}
    serializer_class = s.CompanyCreateSerializer

    def get(self, request):
        full = _may_see_all(request.user)
        rows = selectors.companies(active_only=not full)
        return Response([s.company_out(c, request.user) for c in rows])

    def post(self, request):
        d = s.CompanyCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        company = service.create_company(
            user=request.user, values=s.percent_fields(d.validated_data), ip=client_ip(request)
        )
        return Response(s.company_out(company, request.user), status=201)


class CompanyDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.COMPANIES_READ, "PATCH": P.COMPANIES_MANAGE}
    serializer_class = s.CompanyUpdateSerializer

    def get(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        return Response(s.company_out(company, request.user))

    def patch(self, request, pk):
        d = s.CompanyUpdateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        company = service.update_company(
            user=request.user,
            company_id=pk,
            changes=s.percent_fields(d.validated_data),
            ip=client_ip(request),
        )
        return Response(s.company_out(company, request.user))


class CompanyPricesView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.COMPANIES_READ, "POST": P.COMPANY_PRICES_MANAGE}
    serializer_class = s.CompanyPriceSerializer

    def get(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        return Response(
            [
                {
                    "id": r.pk,
                    "procedure": {"id": r.procedure_id, "name_ar": r.procedure.name_ar},
                    # A center row (branch NULL) is what a branch with no row of its own
                    # charges (MONEY-RULES 4, 23): render it instead of dereferencing NULL.
                    "branch": None
                    if r.branch_id is None
                    else {"id": r.branch_id, "code": r.branch.code},
                    "source": "center" if r.branch_id is None else "branch",
                    "grade": r.grade.code,
                    "amount": fmt_egp(r.amount_pt),
                    "effective_from": r.effective_from.isoformat(),
                }
                for r in billing_selectors.company_price_rows(company)[:1000]
            ]
        )

    def post(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        d = s.CompanyPriceSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        v = d.validated_data
        price = pricing.add_price(
            user=request.user,
            procedure_id=v["procedure"],
            branch_id=v["branch"],
            grade_code=v["grade"],
            amount_pt=v["amount"],
            effective_from=v["effective_from"],
            company_id=company.pk,
            ip=client_ip(request),
        )
        return Response({"id": price.pk, "amount": fmt_egp(price.amount_pt)}, status=201)


class EntryApprovalView(GenericAPIView):
    """Reception asks the company at planning (spec 03: from the system, not by phone)."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPROVALS_REQUEST}

    serializer_class = s.ApprovalRequestSerializer

    def post(self, request, pk):
        d = s.ApprovalRequestSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        entry = selectors.entry_for_user(request.user, pk)
        if entry is None:
            raise NotFoundInBranch("Not found.")
        made = approval_service.request_approval(
            user=request.user,
            entry=entry,
            reason=d.validated_data.get("reason", ""),
            ip=client_ip(request),
        )
        made = ApprovalRequest.objects.select_related(
            "company", "decided_by", "entry__procedure_type", "patient"
        ).get(pk=made.pk)
        return Response(s.approval_out(made), status=201)


class ApprovalListView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPROVALS_READ}

    def get(self, request):
        rows = selectors.approvals_for_user(
            request.user,
            patient_id=int_query(request, "patient", "bad_patient_id"),
            status=request.query_params.get("status"),
        )
        return Response([s.approval_out(r) for r in rows[:200]])


def _scoped_approval(user, pk):
    row = selectors.approval_for_user(user, pk)
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


class ApprovalDecisionView(GenericAPIView):
    """The company reviewer answers: approved, partial or rejected."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPROVALS_DECIDE}
    serializer_class = s.ApprovalDecisionSerializer

    def post(self, request, pk):
        d = s.ApprovalDecisionSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        values = d.validated_data
        share = values.get("insurance_amount")
        total = values.get("total_amount")
        made = approval_service.decide_approval(
            user=request.user,
            request=_scoped_approval(request.user, pk),
            status=values.get("status"),
            approved_percent_bp=percent_to_bp(values.get("approved_percent")),
            company_percent_bp=percent_to_bp(values.get("company_percent")),
            # The serializer hands back a Decimal; parse_egp speaks in the strings the screen
            # sends, so the figure is fixed to two places before it becomes piasters.
            insurance_amount_pt=(
                None if share is None else parse_egp(f"{share:.2f}", field="insurance_amount")
            ),
            total_override_pt=(
                None if total is None else parse_egp(f"{total:.2f}", field="total_amount")
            ),
            reason=values.get("reason", ""),
            ip=client_ip(request),
        )
        made = ApprovalRequest.objects.select_related(
            "company", "decided_by", "entry__procedure_type", "patient"
        ).get(pk=made.pk)
        return Response(s.approval_out(made))


class ApprovalCancelView(GenericAPIView):
    """Reception takes a request back while the company has not answered it (rule 35)."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPROVALS_REQUEST}
    serializer_class = s.ApprovalRequestSerializer

    def post(self, request, pk):
        row = _scoped_approval(request.user, pk)
        made = approval_service.cancel_request(
            user=request.user, request_id=row.pk, ip=client_ip(request)
        )
        made = ApprovalRequest.objects.select_related(
            "company", "decided_by", "entry__procedure_type", "patient"
        ).get(pk=made.pk)
        return Response(s.approval_out(made))


class ClaimBatchListCreateView(GenericAPIView):
    """The month's claims to a company: list them, or build this month's batch."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.CLAIMS_READ, "POST": P.CLAIMS_MANAGE}
    serializer_class = s.ClaimBatchCreateSerializer

    def get(self, request):
        rows = selectors.claim_batches(company_id=int_query(request, "company", "bad_company_id"))
        return Response([s.claim_batch_out(b, line_count=b.line_count) for b in rows])

    def post(self, request):
        d = s.ClaimBatchCreateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        batch = claim_service.open_batch(
            user=request.user,
            company_id=d.validated_data["company"],
            month=d.validated_data["month"],
            ip=client_ip(request),
        )
        return Response(s.claim_batch_out(batch), status=201)


class ClaimBatchDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.CLAIMS_READ}
    serializer_class = s.ClaimBatchCreateSerializer

    def get(self, request, pk):
        batch = selectors.claim_batch_by_id(pk)
        if batch is None:
            raise NotFoundInBranch("Not found.")
        lines = list(batch.lines.all())
        data = s.claim_batch_out(batch, line_count=len(lines))
        data["lines"] = [s.claim_line_out(line) for line in lines]
        return Response(data)


class ClaimBatchSubmitView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.CLAIMS_MANAGE}
    serializer_class = s.ClaimBatchCreateSerializer

    def post(self, request, pk):
        batch = claim_service.submit_batch(user=request.user, batch_id=pk, ip=client_ip(request))
        return Response(s.claim_batch_out(batch))


class ClaimLineSettleView(GenericAPIView):
    """The payer answers one line: paid, paid less, or rejected with a reason (Youssef, 7 Dec)."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.CLAIMS_MANAGE}
    serializer_class = s.ClaimLineSettleSerializer

    def post(self, request, pk):
        d = s.ClaimLineSettleSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        line = claim_service.settle_line(
            user=request.user,
            line_id=pk,
            status=d.validated_data["status"],
            paid_pt=d.validated_data.get("paid") or 0,
            reason=d.validated_data.get("reason", ""),
            ip=client_ip(request),
        )
        return Response(s.claim_line_out(line))


class ClaimBatchSettleView(GenericAPIView):
    """Record what the company paid: the whole claim, part of it, or nothing (late)."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.CLAIMS_MANAGE}
    serializer_class = s.ClaimBatchSettleSerializer

    def post(self, request, pk):
        d = s.ClaimBatchSettleSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        batch = claim_service.settle_batch(
            user=request.user,
            batch_id=pk,
            paid_pt=d.validated_data["paid"],
            notes=d.validated_data.get("notes", ""),
            ip=client_ip(request),
        )
        return Response(s.claim_batch_out(batch))


class CompanyCoverageView(GenericAPIView):
    """The payer's coverage rule: what it carries, and the share that pre-fills the amount."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.COMPANIES_READ, "PUT": P.COMPANIES_MANAGE}
    serializer_class = s.CoverageSetSerializer

    def get(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        rows = list(company.coverages.filter(is_deleted=False).order_by("procedure_code"))
        # A payer with no rule states no exclusion, so it covers everything. That is a real state
        # and it must not read like an empty form (reviewer, 7 Dec): the flag is what lets the
        # screen say "مفيش قاعدة، يعني بيغطي كل حاجة" instead of showing nothing.
        return Response({"rules": [s.coverage_out(r) for r in rows], "has_rules": bool(rows)})

    def put(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        d = s.CoverageSetSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        rows = [
            {
                "procedure_code": r["procedure_code"],
                "is_covered": r["is_covered"],
                "share_percent_bp": percent_to_bp(r.get("share_percent")),
            }
            for r in d.validated_data["rules"]
        ]
        made = service.set_coverage(
            user=request.user, company=company, rows=rows, ip=client_ip(request)
        )
        return Response({"rules": [s.coverage_out(r) for r in made], "has_rules": bool(made)})
