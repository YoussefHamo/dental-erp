"""Branch scoping, IDOR, role checks and audit for the branch API (TESTING.md s2, s3)."""

import pytest
from rest_framework.test import APIClient

from apps.core.models import AuditAction, AuditLog, Branch, Role, RolePermission
from apps.core.tests.helpers import logged_in_client


def branch_id(code):
    return Branch.objects.get(code=code).id


# --- unauthenticated access is refused on every endpoint --------------------------------------
@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("get", "/api/v1/branches/"),
        ("post", "/api/v1/branches/"),
        ("get", "/api/v1/branches/1/"),
        ("patch", "/api/v1/branches/1/"),
        ("get", "/api/v1/audit-logs/"),
        ("get", "/api/v1/auth/me/"),
        ("post", "/api/v1/auth/logout/"),
    ],
)
def test_unauthenticated_access_is_refused(seeded, method, url):
    response = getattr(APIClient(), method)(url)
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "not_authenticated"
    assert error["trace_id"] == response["X-Trace-Id"]


# --- a user cannot read another branch's data -------------------------------------------------
def test_list_returns_only_the_users_branches(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    body = client.get("/api/v1/branches/").json()
    assert [b["code"] for b in body["results"]] == ["MI"]


def test_owner_lists_all_six_branches(make_user):
    client = logged_in_client(make_user("owner"))
    codes = [b["code"] for b in client.get("/api/v1/branches/").json()["results"]]
    assert codes == ["AG", "HV", "MI", "NS", "SM", "WD"]


def test_cross_branch_detail_returns_404_not_403(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    own = client.get(f"/api/v1/branches/{branch_id('MI')}/")
    other = client.get(f"/api/v1/branches/{branch_id('SM')}/")
    assert own.status_code == 200
    assert other.status_code == 404
    assert other.json()["error"]["code"] == "not_found"


def test_cross_branch_404_is_indistinguishable_from_a_missing_id(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    forbidden = client.get(f"/api/v1/branches/{branch_id('SM')}/")
    missing = client.get("/api/v1/branches/999999/")
    assert forbidden.status_code == missing.status_code == 404
    strip = lambda r: {k: v for k, v in r.json()["error"].items() if k != "trace_id"}  # noqa: E731
    assert strip(forbidden) == strip(missing)


def test_user_with_two_branches_sees_exactly_those(make_user):
    client = logged_in_client(make_user("branch_manager", ["SM", "NS"]))
    codes = [b["code"] for b in client.get("/api/v1/branches/").json()["results"]]
    assert codes == ["NS", "SM"]
    assert client.get(f"/api/v1/branches/{branch_id('WD')}/").status_code == 404


def test_soft_deleted_branch_is_gone_for_everyone_including_owner(make_user):
    Branch.objects.get(code="HV").delete()
    owner = logged_in_client(make_user("owner"))
    assert "HV" not in [b["code"] for b in owner.get("/api/v1/branches/").json()["results"]]
    assert owner.get(f"/api/v1/branches/{branch_id_all('HV')}/").status_code == 404


def branch_id_all(code):
    return Branch.all_objects.get(code=code).id


def test_me_lists_only_permitted_branches(make_user):
    client = logged_in_client(make_user("doctor", ["WD"]))
    assert [b["code"] for b in client.get("/api/v1/auth/me/").json()["branches"]] == ["WD"]


# --- role checks ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "role",
    ["reception", "doctor", "branch_manager", "accountant", "warehouse", "hr", "insurance_auditor"],
)
def test_non_owner_roles_cannot_create_or_edit_branches(make_user, role):
    client = logged_in_client(make_user(role, ["MI"]))
    created = client.post("/api/v1/branches/", {"code": "ZZ", "name_ar": "تجربة"}, format="json")
    edited = client.patch(f"/api/v1/branches/{branch_id('MI')}/", {"name_ar": "x"}, format="json")
    assert created.status_code == 403
    assert edited.status_code == 403
    assert not Branch.objects.filter(code="ZZ").exists()


def test_role_check_runs_before_branch_check(make_user):
    # reception lacks branches.manage: 403 even for a branch outside scope (no existence leak
    # difference matters here because the role itself is not allowed to write at all)
    client = logged_in_client(make_user("reception", ["MI"]))
    response = client.patch(f"/api/v1/branches/{branch_id('SM')}/", {"name_ar": "x"}, format="json")
    assert response.status_code == 403


def test_role_with_manage_but_limited_branches_gets_404_cross_branch(make_user):
    role = Role.objects.get(code="hr")  # roles are editable: the owner granted this one
    RolePermission.objects.get_or_create(role=role, codename="branches.manage")
    client = logged_in_client(make_user("hr", ["MI"]))
    assert (
        client.patch(
            f"/api/v1/branches/{branch_id('MI')}/", {"name_ar": "ميامي 2"}, format="json"
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/branches/{branch_id('SM')}/", {"name_ar": "x"}, format="json"
        ).status_code
        == 404
    )
    assert Branch.objects.get(code="SM").name_ar == "سموحة"


def test_permission_denial_is_audited(make_user):
    user = make_user("reception", ["MI"])
    client = logged_in_client(user)
    client.post("/api/v1/branches/", {"code": "ZZ", "name_ar": "x"}, format="json")
    row = AuditLog.objects.get(action=AuditAction.PERMISSION_DENIED)
    assert row.actor == user and row.object_id == "/api/v1/branches/"


# --- audit log records a create and an update -------------------------------------------------
def test_audit_log_records_a_create(make_user):
    owner = make_user("owner")
    client = logged_in_client(owner)
    response = client.post(
        "/api/v1/branches/", {"code": "XX", "name_ar": "فرع جديد", "name_en": "New"}, format="json"
    )
    assert response.status_code == 201
    row = AuditLog.objects.get(action=AuditAction.CREATE)
    assert row.actor == owner
    assert row.role_at_time == "owner"
    assert row.object_type == "branch" and row.object_id == str(response.json()["id"])
    assert row.before is None
    assert row.after == {
        "code": "XX",
        "name_ar": "فرع جديد",
        "name_en": "New",
        "address": "",
        "phone": "",
        "is_active": True,
    }
    assert row.branch.code == "XX"
    assert row.timestamp is not None


def test_a_branch_carries_its_address_and_phone_and_every_edit_is_audited(make_user):
    owner = make_user("owner")
    client = logged_in_client(owner)
    created = client.post(
        "/api/v1/branches/",
        {
            "code": "XX",
            "name_ar": "فرع جديد",
            "address": "شارع 45، ميامي",
            "phone": "03 555 0100",
        },
        format="json",
    )
    assert created.status_code == 201, created.json()
    assert created.json()["address"] == "شارع 45، ميامي"
    assert created.json()["phone"] == "03 555 0100"
    bid = created.json()["id"]
    patched = client.patch(f"/api/v1/branches/{bid}/", {"phone": "03 555 0199"}, format="json")
    assert patched.status_code == 200, patched.json()
    row = AuditLog.objects.get(action=AuditAction.UPDATE)
    assert row.before["phone"] == "03 555 0100" and row.after["phone"] == "03 555 0199"
    # a listed branch shows them, so the screen has something to edit
    listed = next(b for b in client.get("/api/v1/branches/").json()["results"] if b["code"] == "XX")
    assert listed["address"] == "شارع 45، ميامي" and listed["phone"] == "03 555 0199"


def test_a_patch_with_only_an_address_is_a_real_change(make_user):
    client = logged_in_client(make_user("owner"))
    bid = branch_id("MI")
    response = client.patch(
        f"/api/v1/branches/{bid}/", {"address": "2 شارع الجامعة"}, format="json"
    )
    assert response.status_code == 200, response.json()
    assert Branch.objects.get(pk=bid).address == "2 شارع الجامعة"


def test_audit_log_records_an_update_with_before_and_after(make_user):
    owner = make_user("owner")
    client = logged_in_client(owner)
    bid = branch_id("MI")
    response = client.patch(
        f"/api/v1/branches/{bid}/",
        {"name_ar": "ميامي الجديد", "reason": "تصحيح الاسم"},
        format="json",
    )
    assert response.status_code == 200
    row = AuditLog.objects.get(action=AuditAction.UPDATE)
    assert row.actor == owner and row.object_id == str(bid)
    assert row.before["name_ar"] == "ميامي"
    assert row.after["name_ar"] == "ميامي الجديد"
    assert row.reason == "تصحيح الاسم"
    branch = Branch.objects.get(pk=bid)
    assert branch.updated_by == owner and branch.name_ar == "ميامي الجديد"


def test_update_with_no_change_writes_no_audit_row(make_user):
    client = logged_in_client(make_user("owner"))
    client.patch(f"/api/v1/branches/{branch_id('MI')}/", {"name_ar": "ميامي"}, format="json")
    assert not AuditLog.objects.filter(action=AuditAction.UPDATE).exists()


def test_failed_create_writes_no_audit_row(make_user):
    client = logged_in_client(make_user("owner"))
    response = client.post("/api/v1/branches/", {"code": "MI", "name_ar": "dup"}, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "branch_code_taken"
    assert not AuditLog.objects.filter(action=AuditAction.CREATE).exists()


def test_audit_rows_cannot_be_changed_or_deleted(make_user):
    client = logged_in_client(make_user("owner"))
    client.post("/api/v1/branches/", {"code": "XX", "name_ar": "x"}, format="json")
    row = AuditLog.objects.get(action=AuditAction.CREATE)
    row.reason = "tampered"
    with pytest.raises(PermissionError):
        row.save()
    with pytest.raises(PermissionError):
        row.delete()
    with pytest.raises(NotImplementedError):
        AuditLog.objects.all().delete()
    with pytest.raises(NotImplementedError):
        AuditLog.objects.all().update(reason="x")


# --- validation -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "payload",
    [
        {"code": "mi", "name_ar": "x"},
        {"code": "MIA", "name_ar": "x"},
        {"code": "ZZ"},
        {"code": "ZZ", "name_ar": "x" * 121},
        {"code": "ZZ", "name_ar": "x", "center": 2},
        {"code": "ZZ", "name_ar": "x", "is_deleted": True},
    ],
)
def test_branch_create_rejects_bad_input(make_user, payload):
    client = logged_in_client(make_user("owner"))
    response = client.post("/api/v1/branches/", payload, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert not Branch.objects.filter(code="ZZ").exists()


@pytest.mark.parametrize("payload", [{}, {"code": "ZZ"}, {"is_deleted": True}, {"reason": "only"}])
def test_branch_update_rejects_bad_input_and_code_is_immutable(make_user, payload):
    client = logged_in_client(make_user("owner"))
    response = client.patch(f"/api/v1/branches/{branch_id('MI')}/", payload, format="json")
    assert response.status_code == 400
    assert Branch.objects.get(pk=branch_id("MI")).code == "MI"


def test_branch_write_without_csrf_header_is_refused(make_user):
    client = logged_in_client(make_user("owner"))
    client.credentials()
    assert (
        client.post("/api/v1/branches/", {"code": "XX", "name_ar": "x"}, format="json").status_code
        == 403
    )


# --- audit log API ----------------------------------------------------------------------------
def test_manager_reads_only_their_branch_audit_rows(make_user):
    owner = logged_in_client(make_user("owner"))
    owner.patch(f"/api/v1/branches/{branch_id('MI')}/", {"name_ar": "ميامي 1"}, format="json")
    owner.patch(f"/api/v1/branches/{branch_id('SM')}/", {"name_ar": "سموحة 1"}, format="json")
    manager = logged_in_client(make_user("branch_manager", ["MI"]))
    rows = manager.get("/api/v1/audit-logs/").json()["results"]
    assert rows and {r["branch_code"] for r in rows} == {"MI"}


def test_owner_reads_all_audit_rows_including_branchless_ones(make_user):
    owner = logged_in_client(make_user("owner"))
    rows = owner.get("/api/v1/audit-logs/").json()["results"]
    assert any(r["branch_code"] is None and r["action"] == "login_success" for r in rows)


def test_roles_without_audit_permission_get_403(make_user):
    for role in ("reception", "doctor", "accountant"):
        assert (
            logged_in_client(make_user(role, ["MI"])).get("/api/v1/audit-logs/").status_code == 403
        )


def test_audit_log_api_is_read_only_and_filterable(make_user):
    client = logged_in_client(make_user("owner"))
    assert client.post("/api/v1/audit-logs/", {}, format="json").status_code == 403
    rows = client.get("/api/v1/audit-logs/?action=login_success").json()["results"]
    assert rows and {r["action"] for r in rows} == {"login_success"}


# --- performance ------------------------------------------------------------------------------
def test_audit_list_query_count_is_bounded(make_user, django_assert_max_num_queries):
    owner = make_user("owner")
    client = logged_in_client(owner)
    for i in range(30):
        client.patch(
            f"/api/v1/branches/{branch_id('MI')}/", {"name_ar": f"ميامي {i}"}, format="json"
        )
    # 9: the extra one is the person's own overrides lookup in User.permission_codes().
    with django_assert_max_num_queries(9):
        response = client.get("/api/v1/audit-logs/?page_size=50")
    assert response.status_code == 200 and len(response.json()["results"]) >= 30


def test_branch_list_is_paginated_with_a_cursor(make_user):
    client = logged_in_client(make_user("owner"))
    page = client.get("/api/v1/branches/?page_size=2").json()
    assert len(page["results"]) == 2 and page["next"]
    second = client.get(page["next"]).json()
    assert [b["code"] for b in second["results"]] == ["MI", "NS"]


# --- review fixes: duplicate code, deactivation, center, audit filter, atomic audit ---------------
def owner_client(make_user):
    return logged_in_client(make_user("owner"))


def test_duplicate_branch_code_is_a_400_not_a_500(make_user):
    response = owner_client(make_user).post(
        "/api/v1/branches/", {"code": "MI", "name_ar": "x"}, format="json"
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "branch_code_taken"


def test_the_database_allows_only_one_live_center(seeded):
    from django.db import IntegrityError, transaction

    from apps.core.models import Center

    with pytest.raises(IntegrityError), transaction.atomic():
        Center.objects.create(name_ar="مركز آخر")
    assert Center.objects.count() == 1


def test_a_soft_deleted_center_does_not_block_a_replacement(make_user):
    from apps.core.models import Center
    from apps.core.services.bootstrap import ensure_center_and_branches

    owner_client_ = owner_client(make_user)
    Center.objects.get().delete()  # soft delete
    refused = owner_client_.post("/api/v1/branches/", {"code": "ZZ", "name_ar": "x"}, format="json")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "center_missing"
    ensure_center_and_branches()  # creates a live center next to the deleted one
    assert Center.objects.count() == 1 and Center.all_objects.count() == 2
    ok = owner_client_.post("/api/v1/branches/", {"code": "ZZ", "name_ar": "x"}, format="json")
    assert ok.status_code == 201


def test_a_non_duplicate_integrity_error_is_not_reported_as_a_duplicate_code(
    make_user, monkeypatch
):
    """Only the branch-code constraint maps to branch_code_taken."""
    from apps.core.models import Branch
    from apps.core.services import branches

    owner = make_user("owner")

    def broken_create(**kw):
        # name_ar is NOT NULL: violates a different constraint
        return Branch.objects.bulk_create(
            [Branch(center_id=kw["center"].pk, code="QQ", name_ar=None)]
        )

    monkeypatch.setattr(Branch.objects, "create", broken_create)
    from django.db import IntegrityError

    with pytest.raises(IntegrityError):
        branches.create_branch(user=owner, code="QQ", name_ar="x")


def test_deactivating_a_branch_needs_a_reason(make_user):
    client, bid = owner_client(make_user), branch_id("HV")
    refused = client.patch(f"/api/v1/branches/{bid}/", {"is_active": False}, format="json")
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "reason_required"
    assert Branch.objects.get(pk=bid).is_active
    ok = client.patch(
        f"/api/v1/branches/{bid}/",
        {"is_active": False, "reason": "closed for renovation"},
        format="json",
    )
    assert ok.status_code == 200
    row = AuditLog.objects.filter(
        object_type="branch", object_id=str(bid), action=AuditAction.UPDATE
    ).get()
    assert row.reason == "closed for renovation"
    assert row.before["is_active"] is True and row.after["is_active"] is False


def test_an_inactive_branch_stays_readable_for_its_staff_and_is_flagged(make_user):
    """Decision (ARCHITECTURE.md s10): history stays reachable, the UI hides inactive branches."""
    user = make_user("branch_manager", ["MI", "SM"])
    Branch.objects.filter(code="SM").update(is_active=False)
    me = logged_in_client(user).get("/api/v1/auth/me/").json()
    flags = {b["code"]: b["is_active"] for b in me["branches"]}
    assert flags == {"MI": True, "SM": False}


def test_unknown_audit_action_filter_is_a_400(make_user):
    response = owner_client(make_user).get("/api/v1/audit-logs/?action=nonsense")
    assert response.status_code == 400
    assert "action" in response.json()["error"]["field_errors"]


def test_a_failing_audit_write_rolls_the_branch_create_back(make_user, monkeypatch):
    from apps.core.services import branches

    owner = make_user("owner")
    monkeypatch.setattr(
        branches, "record_audit", lambda **kw: (_ for _ in ()).throw(RuntimeError("audit down"))
    )
    with pytest.raises(RuntimeError):
        branches.create_branch(user=owner, code="ZZ", name_ar="x")
    assert not Branch.objects.filter(code="ZZ").exists()


def test_a_failing_audit_write_rolls_the_branch_update_back(make_user, monkeypatch):
    from apps.core.services import branches

    owner = make_user("owner")
    branch = Branch.objects.get(code="MI")
    name = branch.name_ar
    monkeypatch.setattr(
        branches, "record_audit", lambda **kw: (_ for _ in ()).throw(RuntimeError("audit down"))
    )
    with pytest.raises(RuntimeError):
        branches.update_branch(user=owner, branch=branch, changes={"name_ar": "changed"})
    assert Branch.objects.get(code="MI").name_ar == name


def test_empty_audit_action_filter_means_no_filter(make_user):
    response = owner_client(make_user).get("/api/v1/audit-logs/?action=")
    assert response.status_code == 200
