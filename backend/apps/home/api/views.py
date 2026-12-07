from __future__ import annotations

from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.serializers import DateField, IntegerField, Serializer

from apps.billing.money import fmt_egp
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.core.selectors import branches_for_user
from apps.home import selectors


class HomeQuerySerializer(Serializer):
    """`date` is the day the screen shows. It defaults to today on the centre's clock."""

    date = DateField(required=False)
    # The branch the shell is showing. Absent means every branch the person may see.
    branch = IntegerField(required=False, allow_null=True)


def _money_out(money: dict | None) -> dict | None:
    if money is None:
        return None
    return {
        "collected": fmt_egp(money["collected_pt"]),
        "cash": fmt_egp(money["cash_pt"]),
        "refunded": fmt_egp(money["refunded_pt"]),
        "outstanding": fmt_egp(money["outstanding_pt"]),
        "invoices_issued": money["invoices_issued"],
    }


def home_out(data: dict) -> dict:
    """Money leaves as EGP text ("850.00"), the same shape every other screen reads, and times
    leave as ISO instants: the screen's one clock helper turns them into 12-hour text."""
    return {
        "date": data["date"],
        "today": data["today"],
        "view": data["view"],
        "scope": data["scope"],
        "appointments": data["appointments"],
        "money": _money_out(data["money"]),
        "approvals_waiting": data["approvals_waiting"],
        "branches": [
            {
                "id": b["id"],
                "code": b["code"],
                "name_ar": b["name_ar"],
                "appointments": b["appointments"],
                "collected": None if b["collected_pt"] is None else fmt_egp(b["collected_pt"]),
            }
            for b in data["branches"]
        ],
    }


class HomeView(GenericAPIView):
    """The home screen. Read-only, and every block inside it is gated by its own permission:
    the endpoint itself only needs the right to see your branches, which every role has, so a
    warehouse or HR account lands on a real screen instead of an empty one."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.BRANCHES_READ}

    def get(self, request):
        query = HomeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        day = query.validated_data.get("date") or selectors.today_cairo()
        branch = None
        branch_id = query.validated_data.get("branch")
        if branch_id is not None:
            branch = branches_for_user(request.user).filter(pk=branch_id).first()
            if branch is None:
                raise ValidationError({"branch": "That branch is not yours."})
        return Response(home_out(selectors.home_for(request.user, day, branch=branch)))
