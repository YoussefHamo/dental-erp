from __future__ import annotations

import ast
from pathlib import Path

import pytest
from django.test import Client, RequestFactory, override_settings
from rest_framework.test import APIClient

from apps.core.api.views import _client_ip
from apps.core.models import AuditAction, AuditLog, Branch, RoleCode
from apps.core.services.bootstrap import ensure_center_and_branches

BACKEND_APPS_DIR = Path(__file__).resolve().parents[2]


def _imports_in_tree(app_name: str) -> set[str]:
    found: set[str] = set()
    root = BACKEND_APPS_DIR / app_name
    for path in root.rglob("*.py"):
        if "migrations" in path.parts or "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
    return found


def test_strict_one_way_module_isolation():
    core_imports = _imports_in_tree("core")
    assert not any(m.startswith("apps.patients") for m in core_imports), core_imports
    assert not any(m.startswith("apps.appointments") for m in core_imports), core_imports

    patients_imports = _imports_in_tree("patients")
    assert not any(m.startswith("apps.appointments") for m in patients_imports), patients_imports


def test_health_endpoint_ok(db):
    client = APIClient()
    res = client.get("/api/v1/health/")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "ok"}
    assert res["X-Trace-Id"]
    assert res["Cache-Control"] == "no-store"


def test_login_me_logout_by_employee_id_and_username(make_user):
    user, pw = make_user(
        role=RoleCode.RECEPTION, branches=["MI"], employee_id="EMP-1042", username="recep_mi"
    )
    client = APIClient()
    res = client.post(
        "/api/v1/auth/login/", {"identifier": "EMP-1042", "password": pw}, format="json"
    )
    assert res.status_code == 200
    body = res.json()
    assert body["employee_id"] == "EMP-1042"
    assert [b["code"] for b in body["branches"]] == ["MI"]
    assert AuditLog.objects.filter(actor=user, action=AuditAction.LOGIN_SUCCESS).exists()

    me = client.get("/api/v1/auth/me/")
    assert me.status_code == 200
    assert me.json()["role"] == RoleCode.RECEPTION

    out = client.post("/api/v1/auth/logout/")
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me/").status_code == 401

    # Username login also works
    res2 = client.post(
        "/api/v1/auth/login/", {"identifier": "recep_mi", "password": pw}, format="json"
    )
    assert res2.status_code == 200


def test_login_wrong_password_envelope_and_lockout(make_user):
    _, _ = make_user(role=RoleCode.RECEPTION, branches=["MI"], employee_id="EMP-LOCK1")
    client = APIClient()
    for _ in range(5):
        res = client.post(
            "/api/v1/auth/login/",
            {"identifier": "EMP-LOCK1", "password": "wrong-password-123"},
            format="json",
        )
        assert res.status_code == 401
        err = res.json()["error"]
        assert err["code"] == "invalid_credentials"
        assert err["trace_id"]

    locked = client.post(
        "/api/v1/auth/login/",
        {"identifier": "EMP-LOCK1", "password": "wrong-password-123"},
        format="json",
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "account_locked"


def test_csrf_required_on_session_write(make_user):
    _, pw = make_user(role=RoleCode.RECEPTION, branches=["MI"], employee_id="EMP-CSRF1")
    csrf_client = Client(enforce_csrf_checks=True)

    no_csrf = csrf_client.post(
        "/api/v1/auth/login/",
        data={"identifier": "EMP-CSRF1", "password": pw},
        content_type="application/json",
    )
    assert no_csrf.status_code == 403

    token = csrf_client.get("/api/v1/auth/csrf/").json()["csrfToken"]
    with_csrf = csrf_client.post(
        "/api/v1/auth/login/",
        data={"identifier": "EMP-CSRF1", "password": pw},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert with_csrf.status_code == 200

    # Logout without CSRF header must also be rejected
    res = csrf_client.post("/api/v1/auth/logout/", data={}, content_type="application/json")
    assert res.status_code == 403


def test_client_ip_honours_num_proxies():
    rf = RequestFactory()
    req = rf.get(
        "/api/v1/health/",
        REMOTE_ADDR="127.0.0.1",
        HTTP_X_FORWARDED_FOR="203.0.113.9, 198.51.100.2",
    )
    with override_settings(REST_FRAMEWORK={"NUM_PROXIES": 0}):
        assert _client_ip(req) == "127.0.0.1"
    with override_settings(REST_FRAMEWORK={"NUM_PROXIES": 1}):
        assert _client_ip(req) == "198.51.100.2"
    with override_settings(REST_FRAMEWORK={"NUM_PROXIES": 2}):
        assert _client_ip(req) == "203.0.113.9"


def test_login_rejects_unknown_fields(db):
    res = APIClient().post(
        "/api/v1/auth/login/",
        {"identifier": "EMP-1", "password": "abc", "extra": "nope"},
        format="json",
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "validation_error"
    assert "extra" in res.json()["error"]["field_errors"]


def test_soft_delete_and_append_only_audit_guards(seeded):
    mi = seeded["MI"]
    with pytest.raises(RuntimeError):
        mi.delete()
    with pytest.raises(RuntimeError):
        Branch.objects.filter(pk=mi.pk).delete()

    log = AuditLog.objects.create(action=AuditAction.CREATE, resource_type="test", summary="ok")
    log.summary = "tampered"
    with pytest.raises(RuntimeError):
        log.save()
    with pytest.raises(RuntimeError):
        log.delete()


def test_seed_core_is_idempotent_with_six_fixed_branches(db):
    ensure_center_and_branches()
    ensure_center_and_branches()
    codes = set(Branch.objects.values_list("code", flat=True))
    assert codes == {"MI", "SM", "NS", "WD", "AG", "HV"}
