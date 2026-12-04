"""Settings → Permissions S2: one person's own grants and denies (spec 03-roles)."""

from __future__ import annotations

import pytest

from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner_user(make_user):
    return make_user("owner", [])


@pytest.fixture
def owner(owner_user):
    return logged_in_client(owner_user)


@pytest.fixture
def reception_user(make_user):
    return make_user("reception", ["MI"])


def set_overrides(owner, staff_id, rows):
    return owner.patch(f"/api/v1/staff/{staff_id}/permissions/", {"overrides": rows}, format="json")


def test_a_grant_gives_one_person_an_extra_permission(owner, reception_user):
    client = logged_in_client(reception_user)
    assert client.get("/api/v1/claims/").status_code == 403
    r = set_overrides(owner, reception_user.pk, [{"codename": "claims.read", "effect": "grant"}])
    assert r.status_code == 200, r.json()
    assert "claims.read" in r.json()["permissions"]
    assert client.get("/api/v1/claims/").status_code == 200
    # the role is untouched: only this person gained it
    assert not reception_user.role.permissions.filter(codename="claims.read").exists()


def test_a_deny_takes_away_what_the_role_gives(owner, reception_user):
    client = logged_in_client(reception_user)
    assert client.get("/api/v1/patients/").status_code == 200
    r = set_overrides(owner, reception_user.pk, [{"codename": "patients.read", "effect": "deny"}])
    assert r.status_code == 200, r.json()
    assert client.get("/api/v1/patients/").status_code == 403
    assert reception_user.role.permissions.filter(codename="patients.read").exists()


def test_the_owner_holds_everything_and_is_never_overridden(owner, owner_user, make_user):
    own = set_overrides(owner, owner_user.pk, [{"codename": "invoices.read", "effect": "deny"}])
    assert own.status_code == 409, own.json()
    assert own.json()["error"]["code"] == "own_permissions"
    other_owner = make_user("owner", [])
    target = set_overrides(owner, other_owner.pk, [{"codename": "invoices.read", "effect": "deny"}])
    assert target.status_code == 409, target.json()
    assert target.json()["error"]["code"] == "owner_permissions"


def test_roles_manage_is_never_handed_out_through_an_override(owner, reception_user):
    r = set_overrides(owner, reception_user.pk, [{"codename": "roles.manage", "effect": "grant"}])
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "roles_manage_owner_only"


def test_an_unknown_permission_is_refused(owner, reception_user):
    r = set_overrides(owner, reception_user.pk, [{"codename": "nope.read", "effect": "grant"}])
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "unknown_permission"


def test_only_the_owner_touches_the_staff_screen(reception_user):
    client = logged_in_client(reception_user)
    assert client.get("/api/v1/staff/").status_code == 403
    assert (
        client.patch(
            f"/api/v1/staff/{reception_user.pk}/permissions/", {"overrides": []}, format="json"
        ).status_code
        == 403
    )


def test_every_override_change_is_audited(owner, reception_user):
    set_overrides(owner, reception_user.pk, [{"codename": "invoices.read", "effect": "grant"}])
    row = AuditLog.objects.filter(
        object_type="core.User",
        object_id=str(reception_user.pk),
        action="staff.permissions_update",
    ).first()
    assert row is not None
    assert row.after["overrides"] == {"invoices.read": "grant"}


def test_the_staff_list_carries_the_role_the_branches_and_the_overrides(owner, reception_user):
    set_overrides(owner, reception_user.pk, [{"codename": "invoices.read", "effect": "grant"}])
    rows = owner.get("/api/v1/staff/").json()
    mine = next(row for row in rows if row["id"] == reception_user.pk)
    assert mine["role"]["code"] == "reception"
    assert [branch["code"] for branch in mine["branches"]] == ["MI"]
    assert mine["overrides"] == [{"codename": "invoices.read", "effect": "grant"}]
    assert "invoices.read" in mine["permissions"]
