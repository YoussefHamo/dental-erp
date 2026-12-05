"""A temporary password is enforced by the server, not by the browser (SECURITY.md s2).

The reset path hands someone a password that another person typed. Until it is replaced, the
session must reach nothing but the change itself - otherwise one leaked temporary password is the
whole ERP, invoices included.
"""

from __future__ import annotations

import pytest

from apps.core.tests.factories import TEST_PASSWORD
from apps.core.tests.helpers import login, web_client
from apps.patients.tests.helpers import client_for

pytestmark = pytest.mark.django_db

TEMP = "TempPass!2345"
NEW = "Another!2345"

CLOSED_PATHS = (
    "/api/v1/patients/",
    "/api/v1/invoices/",
    "/api/v1/schedule/",
    "/api/v1/staff/",
    "/api/v1/roles/",
    "/api/v1/notifications/",
)


def temp_client(user, password: str = TEMP):
    """A real login with the temporary password, so the middleware sees the real session."""
    client = web_client()
    assert login(client, user, password).status_code == 200
    return client


@pytest.fixture
def temp_person(make_user):
    person = make_user("branch_manager", ["MI"])
    person.set_password(TEMP)
    person.must_change_password = True
    person.save()
    return person


def test_a_temporary_password_reaches_nothing_but_the_change(temp_person):
    client = temp_client(temp_person)
    # The password itself works: this is the person signed in with the temporary one.
    assert client.get("/api/v1/auth/me/").status_code == 200
    for path in CLOSED_PATHS:
        r = client.get(path)
        assert r.status_code == 403, (path, r.status_code, r.content)
        assert r.json()["error"]["code"] == "must_change_password", path
    # Writing is refused too, not only reading.
    refused = client.post("/api/v1/patients/", {}, format="json")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "must_change_password"


def test_the_change_opens_the_rest_of_the_system(temp_person):
    client = temp_client(temp_person)
    changed = client.post(
        "/api/v1/auth/password/",
        {"current_password": TEMP, "new_password": NEW},
        format="json",
    )
    assert changed.status_code == 200, changed.json()
    assert changed.json()["must_change_password"] is False
    for path in CLOSED_PATHS[:3]:
        assert client.get(path).status_code in (200, 400), path


def test_logging_out_is_still_possible(temp_person):
    client = temp_client(temp_person)
    assert client.post("/api/v1/auth/logout/").status_code == 204


def test_a_bearer_token_is_refused_the_same_way(temp_person):
    client = web_client()
    tokens = client.post(
        "/api/v1/auth/token/",
        {"identifier": temp_person.employee_id, "password": TEMP},
        format="json",
    )
    assert tokens.status_code == 200, tokens.json()
    bearer = web_client()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens.json()['access']}")
    r = bearer.get("/api/v1/patients/")
    assert r.status_code == 403, r.json()
    assert r.json()["error"]["code"] == "must_change_password"
    assert bearer.get("/api/v1/auth/me/").status_code == 200


def test_a_person_without_the_flag_is_not_affected(make_user):
    person = make_user("branch_manager", ["MI"])
    person.set_password(TEST_PASSWORD)
    person.must_change_password = False
    person.save()
    client = temp_client(person, TEST_PASSWORD)
    assert client.get("/api/v1/patients/").status_code == 200


def test_the_refusal_is_a_security_event(temp_person):
    from apps.core.models import AuditLog

    client = temp_client(temp_person)
    client.get("/api/v1/patients/")
    assert AuditLog.objects.filter(
        action="permission_denied", object_id="/api/v1/patients/"
    ).exists()


def test_the_reset_path_end_to_end(make_user, temp_person):
    """A manager resets a password; the temporary one is refused everywhere until it is replaced."""
    manager = make_user("branch_manager", ["MI"])
    manager.set_password(TEST_PASSWORD)
    manager.must_change_password = False
    manager.save()
    client = client_for(make_user, "branch_manager", ["MI"])
    r = client.post(f"/api/v1/staff/{temp_person.pk}/password/", {"password": TEMP}, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["must_change_password"] is True

    theirs = temp_client(temp_person)
    assert theirs.get("/api/v1/invoices/").status_code == 403
