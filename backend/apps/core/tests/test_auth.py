from datetime import timedelta

import pytest
from django.contrib.sessions.models import Session
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.core.api.views import AuthRateThrottle
from apps.core.models import AuditAction, AuditLog, User
from apps.core.tests.factories import TEST_PASSWORD
from apps.core.tests.helpers import logged_in_client, login, web_client


def test_login_succeeds_and_returns_me_with_only_permitted_branches(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    response = login(client, user)
    assert response.status_code == 200
    body = response.json()
    assert body["employee_id"] == user.employee_id
    assert [b["code"] for b in body["branches"]] == ["MI"]
    assert body["permissions"] == [
        "appointments.read",
        "appointments.write",
        "approvals.read",
        "approvals.request",
        "branches.read",
        "chart.read",
        "chart.undo_request",
        "companies.pick",
        "installments.manage",
        "invoices.read",
        "invoices.write",
        "money.own_shift",
        "patients.read",
        "patients.write",
        "payments.refund_execute",
        "payments.refund_request",
        "payments.take",
        "plans.accept",
        "plans.read",
        "pricing.read",
        "shifts.manage",
    ]
    assert "password" not in body


def test_login_accepts_email_and_is_case_insensitive(make_user):
    user = make_user("reception", ["MI"], email="Mona@Aljawhara.test")
    client = web_client()
    response = client.post(
        "/api/v1/auth/login/",
        {"identifier": "mona@aljawhara.TEST", "password": TEST_PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["id"] == user.id


@pytest.mark.parametrize("identifier", ["", "NOBODY-1"])
def test_wrong_credentials_look_identical_for_unknown_and_known_users(make_user, identifier):
    user = make_user("reception", ["MI"])
    client = web_client()
    unknown = client.post(
        "/api/v1/auth/login/",
        {"identifier": identifier or "x", "password": "wrong-password-1"},
        format="json",
    )
    known = client.post(
        "/api/v1/auth/login/",
        {"identifier": user.employee_id, "password": "wrong-password-1"},
        format="json",
    )
    assert unknown.status_code == known.status_code == 401
    assert unknown.json()["error"]["code"] == known.json()["error"]["code"] == "invalid_credentials"
    assert unknown.json()["error"]["message"] == known.json()["error"]["message"]


def test_login_without_csrf_token_is_refused(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient(enforce_csrf_checks=True)
    response = client.post(
        "/api/v1/auth/login/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    )
    assert response.status_code == 403


def test_authenticated_write_without_csrf_token_is_refused(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    client.credentials()  # drop the header, keep the session cookie
    assert client.post("/api/v1/auth/logout/").status_code == 403


def test_me_requires_login(seeded):
    assert APIClient().get("/api/v1/auth/me/").status_code == 401


def test_logout_invalidates_the_session_server_side(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    assert client.get("/api/v1/auth/me/").status_code == 200
    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401
    assert AuditLog.objects.filter(action=AuditAction.LOGOUT).count() == 1


def test_session_id_rotates_on_login(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    # Plant an anonymous session, as an attacker would for session fixation.
    session = client.session
    session["planted"] = "x"
    session.save()
    planted = session.session_key
    client.cookies["sessionid"] = planted
    assert login(client, user).status_code == 200
    after = client.cookies["sessionid"].value
    assert after != planted
    assert not Session.objects.filter(session_key=planted).exists()


def test_session_cookie_flags(make_user):
    client = web_client()
    login(client, make_user("reception", ["MI"]))
    cookie = client.cookies["sessionid"]
    assert cookie["httponly"]
    assert cookie["samesite"] == "Lax"


def test_session_expires_after_twelve_idle_hours(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    with freeze_time(timezone.now() + timedelta(hours=11)):
        assert client.get("/api/v1/auth/me/").status_code == 200
    with freeze_time(timezone.now() + timedelta(hours=11 + 13)):
        assert client.get("/api/v1/auth/me/").status_code == 401


def test_session_expires_after_seven_days_even_if_used_every_ten_hours(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    start = timezone.now()
    for hours in range(10, 24 * 7, 10):
        with freeze_time(start + timedelta(hours=hours)):
            assert client.get("/api/v1/auth/me/").status_code == 200
    with freeze_time(start + timedelta(days=7, hours=2)):
        assert client.get("/api/v1/auth/me/").status_code == 401


def test_five_failures_lock_the_account_for_fifteen_minutes(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login/",
            {"identifier": user.employee_id, "password": "bad-password-1"},
            format="json",
        )
        assert r.status_code == 401
    # even the right password is refused while locked, with the same answer as an unknown account
    locked = login(client, user)
    unknown = login(client, type("U", (), {"employee_id": "EMP-0000"})())
    assert locked.status_code == unknown.status_code == 401
    assert (
        locked.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"
    )
    assert locked.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert AuditLog.objects.filter(action=AuditAction.LOGIN_LOCKOUT, actor=user).count() == 1

    with freeze_time(timezone.now() + timedelta(minutes=16)):
        assert login(client, user).status_code == 200


def test_successful_login_resets_the_failure_counter(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    for _ in range(4):
        client.post(
            "/api/v1/auth/login/",
            {"identifier": user.employee_id, "password": "bad-password-1"},
            format="json",
        )
    assert login(client, user).status_code == 200
    user.refresh_from_db()
    assert user.failed_login_count == 0


def test_inactive_user_cannot_log_in(make_user):
    user = make_user("reception", ["MI"])
    User.objects.filter(pk=user.pk).update(is_active=False)
    assert login(web_client(), user).status_code == 401


def test_login_events_are_audited_without_leaking_unknown_identifiers(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    client.post(
        "/api/v1/auth/login/",
        {"identifier": "hunter2-typed-in-wrong-box", "password": "x" * 12},
        format="json",
    )
    login(client, user)
    failure = AuditLog.objects.get(action=AuditAction.LOGIN_FAILURE)
    assert failure.actor is None
    assert "hunter2" not in repr(list(AuditLog.objects.values()))
    assert AuditLog.objects.filter(action=AuditAction.LOGIN_SUCCESS, actor=user).exists()


def test_login_is_rate_limited_per_ip(make_user, monkeypatch):
    monkeypatch.setattr(AuthRateThrottle, "rate", "3/min", raising=False)
    client = web_client()
    codes = [
        client.post(
            "/api/v1/auth/login/", {"identifier": "a", "password": "b" * 12}, format="json"
        ).status_code
        for _ in range(5)
    ]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]


def test_unknown_fields_are_rejected(make_user):
    response = web_client().post(
        "/api/v1/auth/login/",
        {"identifier": "a", "password": "b" * 12, "is_superuser": True},
        format="json",
    )
    assert response.status_code == 400
    assert "is_superuser" in response.json()["error"]["field_errors"]


def test_oversized_strings_are_rejected(seeded):
    response = web_client().post(
        "/api/v1/auth/login/", {"identifier": "a" * 300, "password": "b"}, format="json"
    )
    assert response.status_code == 400


# --- token endpoint for mobile ---------------------------------------------------------------
def test_token_endpoint_issues_bearer_tokens_that_work_without_cookies(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient(enforce_csrf_checks=True)  # no CSRF header needed for bearer auth
    response = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    tokens = response.json()
    assert set(tokens) == {"access", "refresh"}
    assert "sessionid" not in client.cookies

    bearer = APIClient()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    me = bearer.get("/api/v1/auth/me/")
    assert me.status_code == 200 and me.json()["employee_id"] == user.employee_id
    assert AuditLog.objects.filter(action=AuditAction.TOKEN_ISSUED, actor=user).exists()


def test_token_endpoint_refuses_bad_credentials_and_honours_lockout(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient()
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/auth/token/",
                {"identifier": user.employee_id, "password": "bad-password-1"},
                format="json",
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/v1/auth/token/",
            {"identifier": user.employee_id, "password": TEST_PASSWORD},
            format="json",
        ).status_code
        == 401
    )


def test_refresh_rotates_and_the_old_refresh_token_is_dead(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient()
    tokens = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    ).json()
    first = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert first.status_code == 200 and first.json()["refresh"] != tokens["refresh"]
    replay = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert replay.status_code == 401


def test_expired_access_token_is_refused(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient()
    tokens = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    ).json()
    with freeze_time(timezone.now() + timedelta(minutes=11)):
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        assert client.get("/api/v1/auth/me/").status_code == 401


def test_deactivated_user_loses_bearer_access(make_user):
    user = make_user("reception", ["MI"])
    client = APIClient()
    tokens = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    ).json()
    User.objects.filter(pk=user.pk).update(is_active=False)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.get("/api/v1/auth/me/").status_code == 401
