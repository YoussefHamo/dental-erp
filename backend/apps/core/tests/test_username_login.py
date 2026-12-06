"""Signing in by username, and the owner account a real deployment starts with.

The sign-in name is free text on purpose: the owner's is Arabic with a space in it. The employee
id stays a working identifier, so every account that existed before this keeps signing in as it
did.
"""

from __future__ import annotations

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.errors import ValidationFailed
from apps.core.models import Branch, Role, User
from apps.core.services import staff as staff_service
from apps.core.tests.factories import TEST_PASSWORD
from apps.core.tests.helpers import web_client

OWNER_USERNAME = "يوسف خليل"
OWNER_PASSWORD = "99887766554"  # noqa: S105 - synthetic numeric password fixture


def attempt(client, identifier: str, password: str = TEST_PASSWORD):
    return client.post(
        "/api/v1/auth/login/", {"identifier": identifier, "password": password}, format="json"
    )


# --- signing in ------------------------------------------------------------------------------
def test_login_accepts_an_arabic_username_with_a_space(make_user):
    user = make_user("owner", username=OWNER_USERNAME)
    response = attempt(web_client(), f"  {OWNER_USERNAME}  ")  # the field trims the edges
    assert response.status_code == 200
    assert response.json()["id"] == user.id


def test_login_still_accepts_the_employee_id(make_user):
    user = make_user("reception", ["MI"], username=OWNER_USERNAME)
    response = attempt(web_client(), user.employee_id.lower())
    assert response.status_code == 200
    assert response.json()["id"] == user.id


def test_a_username_matches_regardless_of_case_and_is_stored_as_typed(make_user):
    user = make_user("reception", ["MI"], username="Mona Ali")
    assert attempt(web_client(), "mona ali").status_code == 200
    user.refresh_from_db()
    assert user.username == "Mona Ali"


def test_an_unknown_username_is_refused_like_any_other_bad_login(make_user):
    make_user("reception", ["MI"], username=OWNER_USERNAME)
    assert attempt(web_client(), "يوسف خليل آخر").status_code == 401


# --- adding a person -------------------------------------------------------------------------
def _create(user, **over):
    body = {
        "employee_id": "EMP-7700",
        "full_name": "سارة محمد",
        "role_id": Role.objects.get(code="reception").pk,
        "branch_ids": [Branch.objects.get(code="MI").pk],
        "password": "StrongPass!2345",
    }
    body.update(over)
    return staff_service.create_staff(user=user, **body)


def test_a_new_person_signs_in_with_their_id_until_they_have_a_username(make_user):
    owner = make_user("owner")
    person = _create(owner)
    assert person.username == person.employee_id
    assert attempt(web_client(), person.employee_id, password="StrongPass!2345").status_code == 200


def test_a_new_person_can_be_given_a_username(make_user):
    owner = make_user("owner")
    person = _create(owner, username="  سارة محمد  ", password="StrongPass!2345")
    assert person.username == "سارة محمد"
    response = attempt(web_client(), "سارة محمد", password="StrongPass!2345")
    assert response.status_code == 200


def test_a_username_cannot_be_another_persons_employee_id(make_user):
    owner = make_user("owner")
    other = make_user("reception", ["MI"])
    with pytest.raises(ValidationFailed) as refused:
        _create(owner, username=other.employee_id.lower())
    assert refused.value.code == "username_taken"


def test_two_people_cannot_share_a_username_in_any_case(make_user):
    owner = make_user("owner")
    make_user("reception", ["MI"], username="Mona Ali")
    with pytest.raises(ValidationFailed) as refused:
        _create(owner, username="mona ali")
    assert refused.value.code == "username_taken"


# --- the owner account a real deployment starts with -----------------------------------------
@pytest.fixture
def owner_env(monkeypatch):
    monkeypatch.setenv("OWNER_PASSWORD", OWNER_PASSWORD)


def seed_owner(**over):
    options = {
        "username": OWNER_USERNAME,
        "full_name": "يوسف محمد",
        "allow_owner_password_exception": True,
    }
    options.update(over)
    call_command("seed_owner", **options, verbosity=0)


def test_seed_owner_creates_the_owner_with_a_password_the_validators_refuse(seeded, owner_env):
    seed_owner()
    owner = User.objects.get(role__code="owner")
    assert (owner.username, owner.full_name) == (OWNER_USERNAME, "يوسف محمد")
    assert owner.must_change_password is False  # nothing forces him to replace his own choice
    assert owner.check_password(OWNER_PASSWORD)
    response = attempt(web_client(), OWNER_USERNAME, password=OWNER_PASSWORD)
    assert response.status_code == 200
    assert response.json()["id"] == owner.id


def test_seed_owner_updates_one_account_instead_of_making_a_second(seeded, owner_env):
    seed_owner()
    seed_owner(username="يوسف خليل ٢")
    owners = User.objects.filter(role__code="owner")
    assert owners.count() == 1
    assert owners.first().username == "يوسف خليل ٢"


def test_seed_owner_refuses_a_username_that_belongs_to_someone_else(make_user, owner_env):
    make_user("reception", ["MI"], username="Mona Ali")
    with pytest.raises(CommandError):
        seed_owner(username="mona ali")
    assert not User.objects.filter(role__code="owner").exists()


def test_the_change_password_screen_would_refuse_the_same_password(seeded, owner_env):
    """The answer to "can he change it to this again later": no. Same password is refused as
    unchanged, and any all-numeric password is refused by the numeric validator."""
    seed_owner()
    owner = User.objects.get(role__code="owner")
    with pytest.raises(ValidationFailed) as same:
        staff_service.change_own_password(
            user=owner, current_password=OWNER_PASSWORD, new_password=OWNER_PASSWORD
        )
    assert same.value.code == "same_password"
    with pytest.raises(ValidationFailed) as numeric:
        staff_service.change_own_password(
            user=owner, current_password=OWNER_PASSWORD, new_password="01234567890"
        )
    assert numeric.value.code == "weak_password"
    assert numeric.value.field_errors["password"]


def test_owner_bootstrap_validates_password_by_default(seeded, owner_env):
    with pytest.raises(CommandError):
        seed_owner(allow_owner_password_exception=False)
    assert not User.objects.filter(role__code="owner").exists()


def test_ambiguous_cross_identifier_login_fails_closed(make_user):
    first = make_user("reception", ["MI"], username="First Person")
    make_user("reception", ["MI"], username=first.employee_id)
    assert attempt(web_client(), first.employee_id).status_code == 401
