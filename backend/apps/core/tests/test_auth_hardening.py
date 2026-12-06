"""Review fixes: IP failure budget, proxy-aware throttle keys, lockout races, token lifetime,
revocation and atomic audit (SECURITY.md s2, s3, s8)."""

from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.core.api.views import AuthRateThrottle
from apps.core.models import AuditAction, AuditLog, User
from apps.core.services import tokens
from apps.core.tests.factories import TEST_PASSWORD
from apps.core.tests.helpers import logged_in_client, login, web_client


def post_login(client, identifier, secret="bad-password-1", **extra):  # noqa: S107
    return client.post(
        "/api/v1/auth/login/",
        {"identifier": identifier, "password": secret},
        format="json",
        **extra,
    )


def get_tokens(user, client=None):
    client = client or APIClient()
    response = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    return response.json()


def refresh(client, value):
    return client.post("/api/v1/auth/token/refresh/", {"refresh": value}, format="json")


# --- a branch opening at nine -----------------------------------------------------------------
def test_thirty_staff_sign_in_at_once_from_one_address(make_user):
    """Thirty people, one router, one address, all at nine o'clock.

    The address ceiling used to be ten a minute, so a shift change was refused with 429 before a
    single person got in (found in the 600-patient load run, 6 Dec). It is 120 a minute now: four
    times this burst and still a ceiling. The guessing defences do not depend on it - five wrong
    passwords on one account still lock that account, and twenty failures from one address still
    spend that address's hour.
    """
    staff = [make_user("doctor", ["MI"]) for _ in range(30)]
    clients = [web_client() for _ in staff]
    for client, user in zip(clients, staff, strict=True):
        response = login(client, user)
        assert response.status_code == 200, response.json()
    # And the per-account lockout still bites, from that same address.
    victim = staff[0]
    fresh = web_client()
    for _ in range(5):
        post_login(fresh, victim.employee_id, REMOTE_ADDR="10.0.0.7")
    locked = post_login(fresh, victim.employee_id, TEST_PASSWORD, REMOTE_ADDR="10.0.0.7")
    assert locked.status_code == 401
    assert locked.json()["error"]["code"] == "invalid_credentials"


# --- 20 failures per IP per hour (SECURITY.md s3) ---------------------------------------------
def test_twenty_failures_from_one_ip_throttle_even_the_right_password(make_user):
    user = make_user("reception", ["MI"])
    client = web_client()
    for i in range(20):
        assert post_login(client, f"nobody-{i}", REMOTE_ADDR="10.0.0.9").status_code == 401
    blocked = post_login(client, user.employee_id, TEST_PASSWORD, REMOTE_ADDR="10.0.0.9")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    # another IP is unaffected, and the budget resets after the hour
    assert (
        post_login(
            web_client(), user.employee_id, TEST_PASSWORD, REMOTE_ADDR="10.0.0.10"
        ).status_code
        == 200
    )
    with freeze_time(timezone.now() + timedelta(minutes=61)):
        assert (
            post_login(client, user.employee_id, TEST_PASSWORD, REMOTE_ADDR="10.0.0.9").status_code
            == 200
        )


def test_ip_failure_budget_lives_in_a_cache_shared_between_workers():
    from config.settings import base

    assert base.CACHES["default"]["BACKEND"].endswith("db.DatabaseCache")


# --- throttle keying through X-Forwarded-For --------------------------------------------------
def throttle_settings(num_proxies):
    from django.conf import settings

    return {**settings.REST_FRAMEWORK, "NUM_PROXIES": num_proxies}


def test_throttle_ignores_client_supplied_left_hand_forwarded_for_entries(seeded, monkeypatch):
    monkeypatch.setattr(AuthRateThrottle, "rate", "3/min", raising=False)
    with override_settings(REST_FRAMEWORK=throttle_settings(2)):
        client = APIClient()
        codes = [post_login_xff(client, f"spoof-{i}, 203.0.113.7, 10.1.1.1") for i in range(5)]
        assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
        # a different real client behind the same proxies is not throttled
        assert post_login_xff(client, "spoof-9, 198.51.100.4, 10.1.1.1") == 401


def test_throttle_with_one_forwarding_hop_uses_the_only_entry(seeded, monkeypatch):
    monkeypatch.setattr(AuthRateThrottle, "rate", "2/min", raising=False)
    with override_settings(REST_FRAMEWORK=throttle_settings(2)):
        client = APIClient()
        assert [post_login_xff(client, "203.0.113.7") for _ in range(3)] == [401, 401, 429]


def post_login_xff(client, xff):
    return client.post(
        "/api/v1/auth/login/",
        {"identifier": "nobody", "password": "x" * 12},
        format="json",
        HTTP_X_FORWARDED_FOR=xff,
    ).status_code


# --- lockout --------------------------------------------------------------------------------
def test_locked_inactive_and_unknown_accounts_are_indistinguishable(make_user):
    locked = make_user("reception", ["MI"])
    inactive = make_user("reception", ["MI"], is_active=False)
    for _ in range(5):
        post_login(web_client(), locked.employee_id)
    answers = {
        (r.status_code, r.json()["error"]["code"], r.json()["error"]["message"])
        for r in (
            post_login(web_client(), locked.employee_id, TEST_PASSWORD),
            post_login(web_client(), inactive.employee_id, TEST_PASSWORD),
            post_login(web_client(), "EMP-0000", TEST_PASSWORD),
        )
    }
    assert len(answers) == 1
    reasons = set(
        AuditLog.objects.filter(action=AuditAction.LOGIN_FAILURE).values_list("reason", flat=True)
    )
    assert {
        "account_locked",
        "inactive_account",
        "unknown_account",
    } <= reasons  # the log keeps the truth


def test_a_correct_password_cannot_lift_a_lock_that_was_just_set(make_user):
    user = make_user("reception", ["MI"])
    until = timezone.now() + timedelta(minutes=10)
    User.objects.filter(pk=user.pk).update(locked_until=until, failed_login_count=0)
    assert login(web_client(), user).status_code == 401
    user.refresh_from_db()
    assert user.locked_until == until
    assert not AuditLog.objects.filter(action=AuditAction.LOGIN_SUCCESS).exists()


def test_failed_attempts_while_locked_do_not_extend_or_reset_it(make_user):
    user = make_user("reception", ["MI"])
    for _ in range(5):
        post_login(web_client(), user.employee_id)
    user.refresh_from_db()
    until = user.locked_until
    for _ in range(3):
        post_login(web_client(), user.employee_id)
    user.refresh_from_db()
    assert user.locked_until == until and user.failed_login_count == 0
    assert AuditLog.objects.filter(action=AuditAction.LOGIN_LOCKOUT, actor=user).count() == 1


# --- mobile tokens --------------------------------------------------------------------------
def test_token_issue_and_its_audit_commit_together(make_user, monkeypatch):
    user = make_user("reception", ["MI"])
    monkeypatch.setattr(tokens, "_mint", lambda u: (_ for _ in ()).throw(RuntimeError("boom")))
    client = APIClient(raise_request_exception=False)
    response = client.post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": TEST_PASSWORD},
        format="json",
    )
    assert response.status_code == 500
    assert not AuditLog.objects.filter(action=AuditAction.TOKEN_ISSUED).exists()


def test_token_issue_is_audited_once(make_user):
    user = make_user("reception", ["MI"])
    get_tokens(user)
    assert AuditLog.objects.filter(action=AuditAction.TOKEN_ISSUED, actor=user).count() == 1
    assert not AuditLog.objects.filter(action=AuditAction.LOGIN_SUCCESS, actor=user).exists()


def test_refresh_of_a_deactivated_user_is_refused(make_user):
    user = make_user("reception", ["MI"])
    pair = get_tokens(user)
    User.objects.filter(pk=user.pk).update(is_active=False)
    assert refresh(APIClient(), pair["refresh"]).status_code == 401


def test_refresh_of_a_locked_user_is_refused(make_user):
    user = make_user("reception", ["MI"])
    pair = get_tokens(user)
    User.objects.filter(pk=user.pk).update(locked_until=timezone.now() + timedelta(minutes=5))
    assert refresh(APIClient(), pair["refresh"]).status_code == 401
    with freeze_time(timezone.now() + timedelta(minutes=6)):
        assert refresh(APIClient(), pair["refresh"]).status_code == 200


def test_a_mobile_session_has_an_absolute_lifetime_however_often_it_is_refreshed(make_user):
    user = make_user("reception", ["MI"])
    pair = get_tokens(user)
    start = timezone.now()
    client = APIClient()
    current = pair["refresh"]
    for day in range(5, 30, 5):  # refresh every 5 days: each token alone would stay valid
        with freeze_time(start + timedelta(days=day)):
            response = refresh(client, current)
            assert response.status_code == 200
            current = response.json()["refresh"]
    with freeze_time(start + timedelta(days=31)):
        assert refresh(client, current).status_code == 401


def test_token_logout_blacklists_the_refresh_token_and_is_audited(make_user):
    user = make_user("reception", ["MI"])
    pair = get_tokens(user)
    client = APIClient()
    assert (
        client.post(
            "/api/v1/auth/token/logout/", {"refresh": pair["refresh"]}, format="json"
        ).status_code
        == 204
    )
    assert refresh(client, pair["refresh"]).status_code == 401
    assert AuditLog.objects.filter(action=AuditAction.LOGOUT, actor=user).count() == 1


def test_token_logout_with_garbage_is_a_quiet_success(seeded):
    response = APIClient().post("/api/v1/auth/token/logout/", {"refresh": "garbage"}, format="json")
    assert response.status_code == 204
    assert not AuditLog.objects.filter(action=AuditAction.LOGOUT).exists()


def test_refresh_with_an_unknown_or_malformed_token_is_a_401(seeded):
    assert refresh(APIClient(), "not-a-token").status_code == 401
    assert APIClient().post("/api/v1/auth/token/refresh/", {}, format="json").status_code == 400


# --- a password change ends the sessions the old password opened --------------------------------
NEW_PASSWORD = "a-quieter-new-passphrase-1"  # noqa: S105 - test fixture, not a real credential


def change_password(client, current=TEST_PASSWORD, new=NEW_PASSWORD):
    return client.post(
        "/api/v1/auth/password/",
        {"current_password": current, "new_password": new},
        format="json",
    )


def test_a_password_change_ends_the_mobile_sessions_the_old_password_opened(make_user):
    """A refresh token is minted with the password, so replacing the password retires the token.

    The mobile session lasts thirty days and rotates itself, so without this a token copied off a
    phone keeps working for a month - including after the change a person makes *because* they
    think the phone was taken, which is the one moment the change has to help.
    """
    user = make_user("reception", ["MI"])
    # A fresh token is accepted: what follows is about the change, not about rotation.
    assert refresh(APIClient(), get_tokens(user)["refresh"]).status_code == 200
    stolen = get_tokens(user)["refresh"]

    changed = change_password(logged_in_client(user))
    assert changed.status_code == 200, changed.json()

    assert refresh(APIClient(), stolen).status_code == 401


def test_a_token_minted_after_the_change_still_works(make_user):
    """The change ends the old sessions, not the person's ability to sign in on their phone."""
    user = make_user("reception", ["MI"])
    assert change_password(logged_in_client(user)).status_code == 200

    fresh = APIClient().post(
        "/api/v1/auth/token/",
        {"identifier": user.employee_id, "password": NEW_PASSWORD},
        format="json",
    )
    assert fresh.status_code == 200, fresh.json()
    assert refresh(APIClient(), fresh.json()["refresh"]).status_code == 200


def test_a_managers_reset_ends_the_persons_mobile_sessions(make_user):
    """The other way a password changes: a manager hands over a temporary one at the desk."""
    person = make_user("reception", ["MI"])
    stolen = get_tokens(person)["refresh"]

    manager = logged_in_client(make_user("branch_manager", ["MI"]))
    reset = manager.post(
        f"/api/v1/staff/{person.pk}/password/",
        {"password": "handed-over-at-the-desk-1"},
        format="json",
    )
    assert reset.status_code == 200, reset.json()

    assert refresh(APIClient(), stolen).status_code == 401
