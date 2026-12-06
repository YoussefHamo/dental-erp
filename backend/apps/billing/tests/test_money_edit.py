"""Only the owner, the branch manager and the company reviewer change a money amount (Youssef,
6 Dec). Everyone else reads. The rule lives in the services, so the API answers 403 whoever asks."""

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world  # noqa: F401  (reused fixtures)
from apps.billing.tests.helpers import draft, issued, line, open_shift
from apps.billing.models import Invoice
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db

HOLDERS = {"owner", "branch_manager", "insurance_auditor"}
READERS = {"reception", "accountant", "doctor", "warehouse", "hr"}


@pytest.mark.parametrize("role", sorted(HOLDERS | READERS))
def test_3_the_permission_sits_with_exactly_three_roles(role, make_user):
    user = make_user(role, [] if role == "owner" else ["MI"])
    assert user.has_permission_code("money.edit") is (role in HOLDERS)
    me = logged_in_client(user).get("/api/v1/auth/me/").json()
    assert me["can_edit_money"] is (role in HOLDERS)


def _put(world, who, invoice_id):
    return world["c"][who].put(
        f"/api/v1/invoices/{invoice_id}/",
        {"doctor": world["doctor"].pk, "lines": [line(world, "CROWN")]},
        format="json",
    )


def test_3_the_desk_cannot_edit_a_draft_amount_but_the_manager_can(world):
    open_shift(world)
    j = draft(world).json()
    r = _put(world, "reception", j["id"])
    assert r.status_code == 403, r.json()
    assert r.json()["error"]["code"] == "money_edit_forbidden"
    assert Invoice.objects.get(pk=j["id"]).total_pt == 85_000  # nothing moved
    assert _put(world, "manager", j["id"]).status_code == 200


def test_3_the_desk_still_creates_and_issues_and_takes_money(world):
    open_shift(world)
    inv = issued(world)
    r = world["c"]["reception"].post(
        f"/api/v1/invoices/{inv['id']}/payments/",
        {"method": "cash", "amount": "100.00"},
        format="json",
    )
    assert r.status_code == 201, r.json()


def test_3_a_granted_discount_power_does_not_open_money_edit(world):
    """Grants in Settings cannot hand out what the role matrix keeps back: the service asks."""
    from apps.core.models import UserPermission

    UserPermission.objects.create(
        user=world["users"]["reception"], codename="invoices.discount", effect="grant"
    )
    open_shift(world)
    j = draft(world).json()
    r = world["c"]["reception"].put(
        f"/api/v1/invoices/{j['id']}/",
        {
            "doctor": world["doctor"].pk,
            "lines": [line(world, "CROWN", discount="10.00", discount_reason="x")],
        },
        format="json",
    )
    assert r.status_code == 403, r.json()
    assert r.json()["error"]["code"] == "money_edit_forbidden"


def test_3_the_desk_cannot_move_the_insurance_part_but_the_manager_can(world):
    """The company and its coverage are the insurance part of the money (Youssef, 6 Dec)."""
    from apps.insurance.models import Company
    from apps.patients.tests.helpers import payload

    company = Company.objects.create(name="شركة التغطية")
    body = payload(
        full_name="مريم سمير",
        phone_raw="0122 901 7788",
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0900",
        coverage_percent="80.00",
    )
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()  # recording the card at the desk is not an edit
    url = f"/api/v1/patients/{r.json()['id']}/"
    blocked = world["c"]["reception"].patch(
        url, {"coverage_percent": "50.00", "payer_change_reason": "خطاب"}, format="json"
    )
    assert blocked.status_code == 403, blocked.json()
    assert blocked.json()["error"]["code"] == "money_edit_forbidden"
    allowed = world["c"]["manager"].patch(
        url, {"coverage_percent": "50.00", "payer_change_reason": "خطاب"}, format="json"
    )
    assert allowed.status_code == 200, allowed.json()
    assert allowed.json()["coverage_percent"] == "50.00"


def test_3_a_granted_approval_power_does_not_hand_out_money_edit(make_user):
    """A grant in Settings adds a capability, never the money.edit the role matrix keeps back."""
    from apps.core.errors import PermissionDeniedForRole
    from apps.core.models import UserPermission
    from apps.core.permissions import require_money_edit
    from apps.core.tests.helpers import logged_in_client

    user = make_user("reception", ["MI"])
    UserPermission.objects.create(user=user, codename="approvals.decide", effect="grant")
    assert user.has_permission_code("approvals.decide") is True
    assert user.has_permission_code("money.edit") is False
    with pytest.raises(PermissionDeniedForRole):
        require_money_edit(user)
    assert logged_in_client(user).get("/api/v1/auth/me/").json()["can_edit_money"] is False


def test_3_a_money_row_says_who_touched_it_last(world):
    """A last-touch field that is always empty teaches people to trust nothing (reviewer, 6 Dec)."""
    open_shift(world)
    inv = issued(world)
    reception = world["users"]["reception"]
    paid = world["c"]["reception"].post(
        f"/api/v1/invoices/{inv['id']}/payments/",
        {"method": "cash", "amount": "100.00"},
        format="json",
    )
    assert paid.status_code == 201, paid.json()
    row = paid.json()
    assert row["created_by"]["id"] == reception.pk
    assert row["updated_by"]["id"] == reception.pk
    assert row["created_at"] and row["updated_at"]
    # The drawer carries the same four, so a closed shift is not anonymous either.
    drawer = world["c"]["reception"].get("/api/v1/shifts/current/").json()
    assert {"created_by", "created_at", "updated_by", "updated_at"} <= set(drawer)
    assert drawer["created_by"]["id"] == reception.pk
