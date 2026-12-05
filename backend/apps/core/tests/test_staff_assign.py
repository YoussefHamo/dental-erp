"""Settings → Permissions S3: giving one person a role and the branches they work in."""

from __future__ import annotations

import pytest

from apps.core.models import AuditLog, Branch, Role, User, UserPermission
from apps.core.permissions_registry import ALL_PERMISSIONS
from apps.core.selectors import allowed_branch_ids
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


def assign(owner, staff_id, body):
    return owner.patch(f"/api/v1/staff/{staff_id}/", body, format="json")


def test_the_owner_gives_someone_a_new_role(owner, reception_user):
    accountant = Role.objects.get(code="accountant")
    r = assign(owner, reception_user.pk, {"role": accountant.pk})
    assert r.status_code == 200, r.json()
    assert r.json()["role"]["code"] == "accountant"
    assert "claims.read" in r.json()["permissions"]
    # the new role's permissions follow at once
    fresh = User.objects.get(pk=reception_user.pk)
    assert "claims.read" in fresh.permission_codes()
    row = AuditLog.objects.get(action="staff.update", object_id=str(reception_user.pk))
    assert row.before["role"] == "reception" and row.after["role"] == "accountant"


def test_the_owner_assigns_the_branches_someone_works_in(owner, reception_user):
    ns = Branch.objects.get(code="NS")
    r = assign(owner, reception_user.pk, {"branches": [ns.pk]})
    assert r.status_code == 200, r.json()
    assert [b["code"] for b in r.json()["branches"]] == ["NS"]
    # and the person's branch scope follows
    fresh = User.objects.get(pk=reception_user.pk)
    assert allowed_branch_ids(fresh) == {ns.pk}


def test_a_role_and_branches_change_together(owner, reception_user):
    doctor = Role.objects.get(code="doctor")
    ns = Branch.objects.get(code="NS")
    r = assign(owner, reception_user.pk, {"role": doctor.pk, "branches": [ns.pk]})
    assert r.status_code == 200, r.json()
    assert r.json()["role"]["code"] == "doctor"
    assert [b["code"] for b in r.json()["branches"]] == ["NS"]
    row = AuditLog.objects.get(action="staff.update", object_id=str(reception_user.pk))
    assert row.before == {"role": "reception", "branches": ["MI"], "overrides": {}, "grade": ""}
    assert row.after == {"role": "doctor", "branches": ["NS"], "overrides": {}, "grade": ""}


def test_a_new_role_clears_the_overrides_set_against_the_old_one(owner, reception_user):
    r = assign(owner, reception_user.pk, {"branches": [Branch.objects.get(code="MI").pk]})
    assert r.status_code == 200, r.json()
    grant = owner.patch(
        f"/api/v1/staff/{reception_user.pk}/permissions/",
        {"overrides": [{"codename": "claims.read", "effect": "grant"}]},
        format="json",
    )
    assert grant.status_code == 200, grant.json()
    doctor = Role.objects.get(code="doctor")
    r = assign(owner, reception_user.pk, {"role": doctor.pk})
    assert r.status_code == 200, r.json()
    assert r.json()["overrides"] == []
    row = AuditLog.objects.get(action="staff.update", object_id=str(reception_user.pk))
    assert row.before["overrides"] == {"claims.read": "grant"}
    assert row.after["overrides"] == {}


def test_a_deactivated_person_is_never_edited(owner, make_user):
    gone = make_user("reception", ["MI"], is_active=False)
    doctor = Role.objects.get(code="doctor")
    r = assign(owner, gone.pk, {"role": doctor.pk})
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "inactive_staff"
    overrides = owner.patch(
        f"/api/v1/staff/{gone.pk}/permissions/",
        {"overrides": [{"codename": "claims.read", "effect": "grant"}]},
        format="json",
    )
    assert overrides.status_code == 409, overrides.json()
    assert overrides.json()["error"]["code"] == "inactive_staff"


def test_the_owner_holds_everything_even_with_a_deny_row(owner_user):
    UserPermission.objects.create(user=owner_user, codename="invoices.read", effect="deny")
    fresh = User.objects.get(pk=owner_user.pk)
    assert fresh.permission_codes() == ALL_PERMISSIONS


@pytest.fixture
def trusted_with_roles_manage(make_user):
    """A custom role the owner trusted with roles.manage: it moves other people, not itself."""
    role = Role.objects.create(code="hr_lead", name_ar="مسؤول", name_en="HR lead")
    role.permissions.create(codename="roles.manage")
    return make_user("hr_lead", [])


def test_nobody_changes_their_own_role(trusted_with_roles_manage):
    client = logged_in_client(trusted_with_roles_manage)
    doctor = Role.objects.get(code="doctor")
    r = client.patch(
        f"/api/v1/staff/{trusted_with_roles_manage.pk}/", {"role": doctor.pk}, format="json"
    )
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "own_role"


def test_roles_manage_is_enough_to_move_someone_else(trusted_with_roles_manage, reception_user):
    client = logged_in_client(trusted_with_roles_manage)
    accountant = Role.objects.get(code="accountant")
    r = client.patch(f"/api/v1/staff/{reception_user.pk}/", {"role": accountant.pk}, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["role"]["code"] == "accountant"


def test_there_is_only_one_owner(owner, reception_user):
    owner_role = Role.objects.get(code="owner")
    r = assign(owner, reception_user.pk, {"role": owner_role.pk})
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "owner_role"


def test_the_owner_row_is_never_reassigned(owner, owner_user):
    ns = Branch.objects.get(code="NS")
    r = assign(owner, owner_user.pk, {"branches": [ns.pk]})
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "owner_staff"


def test_an_unknown_role_or_branch_is_refused(owner, reception_user):
    bad_role = assign(owner, reception_user.pk, {"role": 999999})
    assert bad_role.status_code == 400, bad_role.json()
    assert bad_role.json()["error"]["code"] == "unknown_role"
    bad_branch = assign(owner, reception_user.pk, {"branches": [999999]})
    assert bad_branch.status_code == 400, bad_branch.json()
    assert bad_branch.json()["error"]["code"] == "unknown_branch"


def test_a_role_that_sees_every_branch_takes_no_branches(owner, reception_user):
    every_branch = Role.objects.create(
        code="auditor", name_ar="مراجع", name_en="Auditor", all_branches=True
    )
    mi = Branch.objects.get(code="MI")
    r = assign(owner, reception_user.pk, {"role": every_branch.pk, "branches": [mi.pk]})
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "all_branches_role"


def test_a_patch_that_changes_nothing_writes_no_audit_row(owner, reception_user):
    before = AuditLog.objects.filter(action="staff.update").count()
    reception = Role.objects.get(code="reception")
    mi = Branch.objects.get(code="MI")
    r = assign(owner, reception_user.pk, {"role": reception.pk, "branches": [mi.pk]})
    assert r.status_code == 200, r.json()
    assert AuditLog.objects.filter(action="staff.update").count() == before


def test_only_roles_manage_reaches_the_staff_endpoints(reception_user):
    client = logged_in_client(reception_user)
    assert client.get("/api/v1/staff/").status_code == 403
    assert client.get(f"/api/v1/staff/{reception_user.pk}/").status_code == 403
    assert client.patch(f"/api/v1/staff/{reception_user.pk}/", {}, format="json").status_code == 403


def test_moving_to_a_role_that_sees_every_branch_clears_the_branch_rows(owner, reception_user):
    every_branch = Role.objects.create(
        code="auditor", name_ar="مراجع", name_en="Auditor", all_branches=True
    )
    r = assign(owner, reception_user.pk, {"role": every_branch.pk})
    assert r.status_code == 200, r.json()
    assert r.json()["branches"] == []
    assert not User.objects.get(pk=reception_user.pk).branches.exists()


def test_a_closed_branch_is_refused(owner, reception_user):
    ns = Branch.objects.get(code="NS")
    ns.is_active = False
    ns.save(update_fields=["is_active"])
    r = assign(owner, reception_user.pk, {"branches": [ns.pk]})
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "inactive_branch"
