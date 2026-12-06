from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.serializers import DateField, IntegerField, Serializer, ValidationError

from apps.billing.money import fmt_egp
from apps.billing.services.common import today_cairo
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.core.selectors import branches_for_user
from apps.reports import selectors


class ReportsQuerySerializer(Serializer):
    """The period the screen shows. `end` defaults to today and `start` to the first of its month,
    so the screen opens on the current month rather than on an empty range."""

    start = DateField(required=False)
    end = DateField(required=False)
    # The branch the shell is showing. Absent means the centre: every branch the person may see.
    branch = IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        end = attrs.get("end") or today_cairo()
        start = attrs.get("start") or selectors.first_of_month(end)
        if start > end:
            raise ValidationError({"start": "The period starts after it ends."})
        return {"start": start, "end": end, "branch": attrs.get("branch")}


def _money_row(row: dict) -> dict:
    """A revenue row leaves with EGP text, the shape every screen reads, and its count."""
    return {
        "key": row["key"],
        "code": row.get("code", ""),
        "name": row["name"],
        "procedures": row["procedures"],
        "gross": fmt_egp(row["gross_pt"]),
        "discount": fmt_egp(row["discount_pt"]),
        "patient": fmt_egp(row["patient_pt"]),
        "company": fmt_egp(row["company_pt"]),
    }


def reports_out(data: dict) -> dict:
    money = data["money"]
    bridge = data["bridge"]
    receivables = data["receivables"]
    attendance = data["attendance"]
    return {
        "start": data["start"],
        "end": data["end"],
        "scope": data["scope"],
        "money": {
            "collected": fmt_egp(money["collected_pt"]),
            "cash": fmt_egp(money["cash_pt"]),
            "refunded": fmt_egp(money["refunded_pt"]),
            "outstanding": fmt_egp(money["outstanding_pt"]),
            "invoices_issued": money["invoices_issued"],
        },
        "bridge": {
            "invoices": bridge["invoices"],
            "invoiced": fmt_egp(bridge["invoiced_pt"]),
            "paid": fmt_egp(bridge["paid_pt"]),
            "advance": fmt_egp(bridge["advance_pt"]),
            "outstanding": fmt_egp(bridge["outstanding_pt"]),
            "backed": fmt_egp(bridge["backed_pt"]),
            "unbacked": fmt_egp(bridge["unbacked_pt"]),
            "completed_unissued": fmt_egp(bridge["completed_unissued_pt"]),
            "completed_unissued_count": bridge["completed_unissued"],
        },
        "by_branch": [_money_row(row) for row in data["by_branch"]],
        "by_doctor": [_money_row(row) for row in data["by_doctor"]],
        "by_procedure": [_money_row(row) for row in data["by_procedure"]],
        "receivables": None
        if receivables is None
        else {
            "claimed": fmt_egp(receivables["claimed_pt"]),
            "paid": fmt_egp(receivables["paid_pt"]),
            "due": fmt_egp(receivables["due_pt"]),
            "companies": [
                {
                    "key": row["key"],
                    "name": row["name"],
                    "claimed": fmt_egp(row["claimed_pt"]),
                    "paid": fmt_egp(row["paid_pt"]),
                    "due": fmt_egp(row["due_pt"]),
                }
                for row in receivables["companies"]
            ],
        },
        "attendance": {
            "by_status": attendance["by_status"],
            "seen": attendance["seen"],
            "missed": attendance["missed"],
            "no_show_bp": attendance["no_show_bp"],
        },
    }


class ReportsView(GenericAPIView):
    """The reports screen: one period, four blocks, all read from rows other screens own.

    Its own right (`reports.read`), held by the owner, a branch manager and the accountant. The
    receivables block is additionally gated on `claims.read`, because contracted money is the
    claims module's and not a branch's."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.REPORTS_READ}

    def get(self, request):
        query = ReportsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        period = query.validated_data
        branch = None
        if period["branch"] is not None:
            # A branch the person cannot see is refused the same way the permission itself would
            # be, rather than silently reporting the centre.
            branch = branches_for_user(request.user).filter(pk=period["branch"]).first()
            if branch is None:
                raise ValidationError({"branch": "That branch is not yours."})
        data = selectors.report_for(request.user, period["start"], period["end"], branch)
        return Response(reports_out(data))
