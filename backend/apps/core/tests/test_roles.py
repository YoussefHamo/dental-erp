"""Settings → Permissions S1: roles are data the owner edits (spec 03-roles)."""

from __future__ import annotations

import pytest

from apps.core import permissions_registry as registry
from apps.core.models import AuditLog, Role, RolePermission
from apps.core.permissions_registry import (
    ALL_PERMISSIONS,
    PERMISSION_CATALOGUE,
    P,
    catalogue,
)
from apps.core.services.bootstrap import sync_roles
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(make_user):
    return logged_in_client(make_user("owner", []))


@pytest.fixture
def reception(make_user):
    return logged_in_client(make_user("reception", ["MI"]))


def new_role(owner, code="xray", permissions=("patients.read", "chart.read")):
    return owner.post(
        "/api/v1/roles/",
        {
            "code": code,
            "name_ar": "أشعة",
            "name_en": "X-ray",
            "permissions": list(permissions),
        },
        format="json",
    )


def test_the_catalogue_covers_every_permission_exactly_once():
    rows = [row for _, _, permissions in PERMISSION_CATALOGUE for row in permissions]
    codenames = [codename for codename, _, _ in rows]
    assert len(codenames) == len(set(codenames))
    assert set(codenames) == ALL_PERMISSIONS
    assert all(module_ar and module_en for module_ar, module_en, _ in PERMISSION_CATALOGUE)
    assert all(label_ar and label_en for _, label_ar, label_en in rows)


def test_the_catalogue_endpoint_groups_the_permissions(owner):
    r = owner.get("/api/v1/permissions/")
    assert r.status_code == 200, r.json()
    modules = r.json()["modules"]
    assert sum(len(m["permissions"]) for m in modules) == len(ALL_PERMISSIONS)
    assert modules == catalogue()


def test_the_owner_creates_a_role_and_it_works_at_once(owner, make_user):
    r = new_role(owner)
    assert r.status_code == 201, r.json()
    made = r.json()
    assert made["is_system"] is False
    assert made["permissions"] == ["chart.read", "patients.read"]
    client = logged_in_client(make_user("xray", ["MI"]))
    assert client.get("/api/v1/patients/").status_code == 200
    assert client.get("/api/v1/invoices/").status_code == 403


def test_only_the_owner_manages_roles(reception):
    assert reception.get("/api/v1/roles/").status_code == 403
    assert new_role(reception).status_code == 403
    assert reception.get("/api/v1/permissions/").status_code == 403


def test_a_system_code_and_an_unknown_permission_are_refused(owner):
    taken = owner.post(
        "/api/v1/roles/",
        {"code": "doctor", "name_ar": "د", "name_en": "D", "permissions": []},
        format="json",
    )
    assert taken.status_code == 400, taken.json()
    assert taken.json()["error"]["code"] == "role_code_taken"
    unknown = owner.post(
        "/api/v1/roles/",
        {"code": "xray", "name_ar": "أشعة", "name_en": "X-ray", "permissions": ["nope.read"]},
        format="json",
    )
    assert unknown.status_code == 400, unknown.json()
    assert unknown.json()["error"]["code"] == "unknown_permission"


def test_editing_a_system_role_takes_effect_at_once(owner, make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    assert client.get("/api/v1/patients/").status_code == 200
    role = Role.objects.get(code="reception")
    kept = sorted(set(role.permissions.values_list("codename", flat=True)) - {"patients.read"})
    r = owner.patch(f"/api/v1/roles/{role.pk}/", {"permissions": kept}, format="json")
    assert r.status_code == 200, r.json()
    assert client.get("/api/v1/patients/").status_code == 403


def test_the_owner_role_is_never_edited_or_deleted(owner):
    role = Role.objects.get(code="owner")
    assert (
        owner.patch(
            f"/api/v1/roles/{role.pk}/", {"permissions": ["patients.read"]}, format="json"
        ).status_code
        == 409
    )
    assert owner.delete(f"/api/v1/roles/{role.pk}/").status_code == 409
    assert set(role.permissions.values_list("codename", flat=True)) == ALL_PERMISSIONS


def test_a_system_role_cannot_be_deleted(owner):
    role = Role.objects.get(code="warehouse")
    r = owner.delete(f"/api/v1/roles/{role.pk}/")
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "system_role_fixed"
    assert Role.objects.filter(code="warehouse").exists()


def test_a_role_with_people_on_it_is_not_deleted(owner, make_user):
    role_id = new_role(owner).json()["id"]
    user = make_user("xray", ["MI"])
    in_use = owner.delete(f"/api/v1/roles/{role_id}/")
    assert in_use.status_code == 409, in_use.json()
    assert in_use.json()["error"]["code"] == "role_in_use"
    user.role = Role.objects.get(code="reception")
    user.save(update_fields=["role"])
    assert owner.delete(f"/api/v1/roles/{role_id}/").status_code == 204
    assert not Role.objects.filter(pk=role_id).exists()


def test_every_change_is_audited(owner):
    role_id = new_role(owner).json()["id"]
    owner.patch(f"/api/v1/roles/{role_id}/", {"name_en": "Radiology"}, format="json")
    owner.delete(f"/api/v1/roles/{role_id}/")
    actions = set(AuditLog.objects.filter(object_type="core.Role").values_list("action", flat=True))
    assert {"roles.create", "roles.update", "roles.delete"} <= actions


def test_seeding_does_not_restore_a_permission_the_owner_removed(owner):
    role = Role.objects.get(code="reception")
    RolePermission.objects.filter(role=role, codename="patients.read").delete()
    sync_roles()
    assert not role.permissions.filter(codename="patients.read").exists()


def test_the_owner_holds_every_permission_even_after_a_removal(seeded):
    """The owner is the way back in, so seeding always restores the whole catalogue to it."""
    role = Role.objects.get(code="owner")
    RolePermission.objects.filter(role=role, codename="claims.read").delete()
    sync_roles()
    assert set(role.permissions.values_list("codename", flat=True)) == ALL_PERMISSIONS


def test_a_new_permission_lands_and_an_owner_removal_stays(seeded, monkeypatch):
    """A codename new to the release reaches its roles once; a removed one never comes back."""
    reception = Role.objects.get(code="reception")
    RolePermission.objects.filter(role=reception, codename="patients.read").delete()
    monkeypatch.setitem(
        registry.ROLE_MATRIX,
        "reception",
        registry.ROLE_MATRIX["reception"] | {"inventory.read"},
    )
    monkeypatch.setattr(registry, "ALL_PERMISSIONS", registry.ALL_PERMISSIONS | {"inventory.read"})
    sync_roles()
    held = set(reception.permissions.values_list("codename", flat=True))
    assert "patients.read" not in held
    assert "inventory.read" in held
    owner = set(Role.objects.get(code="owner").permissions.values_list("codename", flat=True))
    assert "inventory.read" in owner


def test_roles_manage_is_the_owners_alone(owner):
    made = owner.post(
        "/api/v1/roles/",
        {"code": "boss", "name_ar": "مدير", "name_en": "Boss", "permissions": ["roles.manage"]},
        format="json",
    )
    assert made.status_code == 400, made.json()
    assert made.json()["error"]["code"] == "roles_manage_owner_only"
    role = Role.objects.get(code="reception")
    wanted = sorted(set(role.permissions.values_list("codename", flat=True)) | {"roles.manage"})
    patched = owner.patch(f"/api/v1/roles/{role.pk}/", {"permissions": wanted}, format="json")
    assert patched.status_code == 400, patched.json()
    assert patched.json()["error"]["code"] == "roles_manage_owner_only"


def test_a_deleted_role_code_can_be_used_again(owner):
    first = new_role(owner).json()["id"]
    assert owner.delete(f"/api/v1/roles/{first}/").status_code == 204
    again = new_role(owner)
    assert again.status_code == 201, again.json()


def test_a_patch_with_no_changes_writes_no_audit_row(owner):
    role = Role.objects.get(code="reception")
    before = AuditLog.objects.filter(object_type="core.Role").count()
    r = owner.patch(f"/api/v1/roles/{role.pk}/", {}, format="json")
    assert r.status_code == 200, r.json()
    assert AuditLog.objects.filter(object_type="core.Role").count() == before


def test_the_undo_permissions_split_asking_from_the_two_decisions():
    """Spec 04 says the doctor has no undo by default and reception then the manager decide;
    03 says the doctor accepts or rejects. Asking, the money decision and the clinical
    confirmation are therefore three rows, and no role holds a decision it would answer for
    itself (MONEY-RULES 37)."""
    doctor = registry.ROLE_MATRIX[registry.RoleCode.DOCTOR]
    reception = registry.ROLE_MATRIX[registry.RoleCode.RECEPTION]
    manager = registry.ROLE_MATRIX[registry.RoleCode.BRANCH_MANAGER]
    owner = registry.ROLE_MATRIX[registry.RoleCode.OWNER]

    assert P.CHART_UNDO_REQUEST in doctor
    assert P.CHART_UNDO_CONFIRM in doctor
    assert P.CHART_UNDO_APPROVE not in doctor
    assert P.CHART_UNDO_DIRECT not in doctor

    assert P.CHART_UNDO_REQUEST in reception
    assert P.CHART_UNDO_CONFIRM not in reception
    assert P.CHART_UNDO_APPROVE not in reception

    assert P.CHART_UNDO_APPROVE in manager
    assert P.CHART_UNDO_CONFIRM not in manager

    assert {
        P.CHART_UNDO_REQUEST,
        P.CHART_UNDO_APPROVE,
        P.CHART_UNDO_CONFIRM,
        P.CHART_UNDO_DIRECT,
    } <= owner
