from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.billing import selectors as billing_selectors
from apps.billing.money import fmt_egp
from apps.billing.services import pricing
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch, ValidationFailed
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.insurance import selectors
from apps.insurance.api import serializers as s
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
            user=request.user, values=dict(d.validated_data), ip=client_ip(request)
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
            changes=dict(d.validated_data),
            ip=client_ip(request),
        )
        return Response(s.company_out(company, request.user))


PRICE_PAGE = 500
PRICE_PAGE_MAX = 1000


class CompanyPricesView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.COMPANIES_READ, "POST": P.COMPANY_PRICES_MANAGE}
    serializer_class = s.CompanyPriceSerializer

    def get(self, request, pk):
        company = selectors.company_by_id(pk)
        if company is None:
            raise NotFoundInBranch("Not found.")
        total = billing_selectors.company_price_rows(company).count()
        try:
            limit = int(request.query_params.get("limit", PRICE_PAGE))
            offset = int(request.query_params.get("offset", 0))
        except ValueError:
            raise ValidationFailed("limit and offset must be whole numbers.") from None
        limit = min(max(limit, 1), PRICE_PAGE_MAX)
        offset = max(offset, 0)
        rows = billing_selectors.company_price_rows(company)[offset : offset + limit]
        return Response(
            {
                "count": total,
                "limit": limit,
                "offset": offset,
                "results": [
                    {
                        "id": r.pk,
                        "procedure": {"id": r.procedure_id, "name_ar": r.procedure.name_ar},
                        "branch": {"id": r.branch_id, "code": r.branch.code},
                        "grade": r.grade.code,
                        "amount": fmt_egp(r.amount_pt),
                        "effective_from": r.effective_from.isoformat(),
                    }
                    for r in rows
                ],
            }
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
