from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.billing import selectors as billing_selectors
from apps.billing.money import fmt_egp
from apps.billing.services import pricing
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.insurance import selectors
from apps.insurance.api import serializers as s
from apps.insurance.api.serializers import percent_to_bp
from apps.insurance.models import ApprovalRequest
from apps.insurance.services import approvals as approval_service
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
                    "branch": {"id": r.branch_id, "code": r.branch.code},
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
        made = ApprovalRequest.objects.select_related("company", "decided_by").get(pk=made.pk)
        return Response(s.approval_out(made), status=201)


class ApprovalListView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPROVALS_READ}

    def get(self, request):
        rows = selectors.approvals_for_user(
            request.user,
            patient_id=request.query_params.get("patient"),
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
        made = approval_service.decide_approval(
            user=request.user,
            request=_scoped_approval(request.user, pk),
            status=values["status"],
            approved_percent_bp=percent_to_bp(values.get("approved_percent")),
            reason=values.get("reason", ""),
            ip=client_ip(request),
        )
        made = ApprovalRequest.objects.select_related("company", "decided_by").get(pk=made.pk)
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
        made = ApprovalRequest.objects.select_related("company", "decided_by").get(pk=made.pk)
        return Response(s.approval_out(made))
