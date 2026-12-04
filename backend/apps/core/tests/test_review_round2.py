"""Second review round: forged forwarded addresses, the fixed-hour IP window, the production
cache path, inactive-branch enforcement."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import connection, models
from django.test import override_settings
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.core.errors import InvariantViolation
from apps.core.models import (
    AuditLog,
    Branch,
    BranchScopedModel,
    InactiveBranchError,
    LoginFailureWindow,
)
from apps.core.net import client_address
from apps.core.services import auth as auth_service
from apps.core.tests.factories import TEST_PASSWORD


def settings_with(num_proxies):
    from django.conf import settings

    return {**settings.REST_FRAMEWORK, "NUM_PROXIES": num_proxies}


def post_login(client, identifier, secret="bad-password-1", **extra):  # noqa: S107
    return client.post(
        "/api/v1/auth/login/",
        {"identifier": identifier, "password": secret},
        format="json",
        **extra,
    )


# --- N1: forged X-Forwarded-For ------------------------------------------------------------
class FakeRequest:
    def __init__(self, xff=None, remote="10.9.9.9"):
        self.META = {"REMOTE_ADDR": remote}
        if xff is not None:
            self.META["HTTP_X_FORWARDED_FOR"] = xff
        self.headers = {"x-forwarded-for": xff} if xff is not None else {}


def test_one_proxy_takes_the_last_entry_so_a_forged_left_entry_is_ignored():
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        assert client_address(FakeRequest("9.9.9.9, 203.0.113.7")) == "203.0.113.7"


@pytest.mark.parametrize("xff", ["attacker, 203.0.113.7", "attacker", "999.1.1.1", "1.2.3.4:80"])
def test_a_malformed_address_falls_back_to_the_socket_peer(xff):
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        assert client_address(FakeRequest(xff, remote="10.9.9.9")) in {"10.9.9.9", "203.0.113.7"}
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        assert client_address(FakeRequest("not-an-ip", remote="10.9.9.9")) == "10.9.9.9"


def test_no_valid_address_at_all_yields_none():
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        assert client_address(FakeRequest("junk", remote="also-junk")) is None


def test_a_forged_non_ip_forwarded_for_is_counted_not_a_500(seeded):
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        client = APIClient()
        for _ in range(3):
            r = post_login(client, "nobody", HTTP_X_FORWARDED_FOR="attacker, not-an-ip")
            assert r.status_code == 401
    assert LoginFailureWindow.objects.get().count == 3


def test_fifteen_attempts_with_different_forged_left_entries_share_one_budget(seeded):
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        client = APIClient()
        codes = [
            post_login(client, f"u{i}", HTTP_X_FORWARDED_FOR=f"9.9.9.{i}, 203.0.113.7").status_code
            for i in range(22)
        ]
    assert codes[:20] == [401] * 20 and codes[20:] == [429, 429]
    assert LoginFailureWindow.objects.count() == 1


def test_audit_rows_never_receive_a_non_ip(seeded):
    with override_settings(REST_FRAMEWORK=settings_with(1)):
        post_login(APIClient(), "nobody", HTTP_X_FORWARDED_FOR="evil, 203.0.113.7")
    assert AuditLog.objects.get().ip == "203.0.113.7"


# --- N2: the window holds its hour and loses no increments ----------------------------------
def test_the_window_is_fixed_not_sliding(db):
    start = timezone.now()
    with freeze_time(start):
        auth_service._count_ip_failure("1.1.1.1")
    for minutes in (10, 20, 30, 40, 50, 58):  # failures keep arriving; the start never moves
        with freeze_time(start + timedelta(minutes=minutes)):
            auth_service._count_ip_failure("1.1.1.1")
    window = LoginFailureWindow.objects.get()
    assert window.count == 7 and window.window_start == start
    with freeze_time(start + timedelta(minutes=59)):
        for _ in range(13):
            auth_service._count_ip_failure("1.1.1.1")
        assert auth_service._ip_budget_spent("1.1.1.1")
    with freeze_time(start + timedelta(minutes=61)):
        assert not auth_service._ip_budget_spent("1.1.1.1")
        auth_service._count_ip_failure("1.1.1.1")
    assert LoginFailureWindow.objects.get().count == 1


def test_every_increment_is_counted(db):
    for _ in range(7):
        auth_service._count_ip_failure("2.2.2.2")
    assert LoginFailureWindow.objects.get().count == 7


def test_stale_windows_are_pruned(db):
    old = timezone.now() - timedelta(hours=3)
    LoginFailureWindow.objects.create(key="stale", window_start=old, count=5)
    auth_service._count_ip_failure("3.3.3.3")
    assert not LoginFailureWindow.objects.filter(key="stale").exists()


# --- N3: login and throttling through the production DatabaseCache --------------------------
DB_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}


@pytest.mark.django_db(transaction=True)
def test_login_and_throttling_run_against_the_database_cache(make_user):
    with override_settings(CACHES=DB_CACHE):
        call_command("createcachetable", verbosity=0)
        user = make_user("reception", ["MI"])
        client = APIClient()
        assert post_login(client, user.employee_id, TEST_PASSWORD).status_code == 200
        codes = [post_login(APIClient(), "nobody").status_code for _ in range(40)]
        assert 429 in codes  # 429 comes from the IP budget; throttle ran on the DB cache
        with connection.cursor() as cur:  # the cache really is the database table
            cur.execute("SELECT count(*) FROM django_cache")
            assert cur.fetchone()[0] > 0


# --- N9: inactive branches cannot receive new records ----------------------------------------
class GuardedNote(BranchScopedModel):
    body = models.CharField(max_length=40, default="")

    class Meta:
        app_label = "core"


@pytest.fixture
def guarded_table(db):
    with connection.schema_editor() as editor:
        editor.create_model(GuardedNote)


def test_creating_a_record_in_an_inactive_branch_is_refused(guarded_table, seeded):
    branch = Branch.objects.get(code="HV")
    Branch.objects.filter(pk=branch.pk).update(is_active=False)
    with pytest.raises(InactiveBranchError):
        GuardedNote.objects.create(branch=branch)
    with pytest.raises(InactiveBranchError):
        GuardedNote(branch=branch).save()
    with pytest.raises(InactiveBranchError):
        GuardedNote.objects.bulk_create([GuardedNote(branch=branch)])
    assert GuardedNote.objects.count() == 0
    assert issubclass(InactiveBranchError, InvariantViolation)  # API maps it to a 409


def test_existing_records_in_a_branch_that_later_closes_stay_editable(guarded_table, seeded):
    branch = Branch.objects.get(code="HV")
    note = GuardedNote.objects.create(branch=branch, body="old")
    Branch.objects.filter(pk=branch.pk).update(is_active=False)
    note.body = "closed out"
    note.save()
    assert GuardedNote.objects.get(pk=note.pk).body == "closed out"


def test_a_soft_deleted_branch_refuses_new_records(guarded_table, seeded):
    branch = Branch.objects.get(code="HV")
    branch.delete()  # soft delete; is_active stays True
    assert Branch.all_objects.get(pk=branch.pk).is_active
    with pytest.raises(InactiveBranchError):
        GuardedNote.objects.create(branch=branch)
    assert GuardedNote.objects.count() == 0


def test_active_branches_accept_records(guarded_table, seeded):
    assert GuardedNote.objects.create(branch=Branch.objects.get(code="MI")).pk


def test_every_branch_scoped_model_keeps_the_inactive_branch_guard():
    """Fails if a business model overrides save() or its manager and drops the guard."""
    from django.apps import apps

    from apps.core.models import BranchScopedManager

    for model in apps.get_models():
        if not issubclass(model, BranchScopedModel) or model._meta.abstract:
            continue
        assert model.save is BranchScopedModel.save, f"{model.__name__} overrides save()"
        assert isinstance(model._default_manager, BranchScopedManager) or isinstance(
            model.objects, BranchScopedManager
        ), f"{model.__name__} replaces the guarded manager"
