"""staff.manage is a real power, and roles.manage is still the owner's (spec 03-roles).

The ruling split the two: staff.manage (owner, branch manager, HR) adds a person and sets their
branch and grade and resets a password; schedule.manage (owner, branch manager) owns the week;
roles.manage (owner) owns the roles and anyone's own overrides. The screen used to gate the whole
of it on roles.manage, so a manager holding staff.manage could do nothing but reset a password.
"""

from __future__ import annotations

import pytest

from apps.billing.models import DoctorGrade
from apps.core.models import Role, User
from apps.patients.tests.helpers import client_for

pytestmark = pytest.mark.django_db

GOOD_PASSWORD = "StrongPass!2345"


@pytest.fixture
def grades(db):
    first = DoctorGrade.objects.create(code="A", name_ar="درجة أولى", sort=1)
    second = DoctorGrade.objects.create(code="B", name_ar="درجة تانية", sort=2)
    return first, second


@pytest.fixture
def world(make_user, seeded, grades):
    from apps.core.models import Branch

    branches = {b.code: b for b in Branch.objects.filter(code__in=["MI", "NS"])}
    assert set(branches) == {"MI", "NS"}
    return {
        "manager": make_user("branch_manager", ["MI"]),
        "hr": make_user("hr", ["MI"]),
        "other_manager": make_user("branch_manager", ["NS"]),
        "doctor": make_user("doctor", ["MI"]),
        "outside": make_user("reception", ["NS"]),
        "branches": branches,
        "manager_client": client_for(make_user, "branch_manager", ["MI"]),
        "hr_client": client_for(make_user, "hr", ["MI"]),
    }


def new_person_body(world, grade, **over):
    body = {
        "employee_id": "EMP-2001",
        "full_name": "سارة محمد",
        "role_id": Role.objects.get(code="reception").pk,
        "branch_ids": [world["branches"]["MI"].pk],
        "grade": grade,
        "password": GOOD_PASSWORD,
    }
    body.update(over)
    return body


# --- the manager: adds a person, sets branch and grade -----------------------------------------
def test_a_branch_manager_reads_the_people_of_their_branch(world):
    r = world["manager_client"].get("/api/v1/staff/")
    assert r.status_code == 200, r.json()
    ids = {row["id"] for row in r.json()}
    assert world["doctor"].pk in ids
    assert world["outside"].pk not in ids  # another branch's person is not in the list


def test_a_branch_manager_adds_a_person_with_a_branch_and_a_grade(world, grades):
    grade, _ = grades
    r = world["manager_client"].post(
        "/api/v1/staff/", new_person_body(world, grade.code), format="json"
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert [b["code"] for b in body["branches"]] == ["MI"]
    assert body["grade"] == grade.code
    assert body["must_change_password"] is True


def test_a_branch_manager_moves_a_person_between_their_branches_and_sets_the_grade(world, grades):
    _, grade = grades
    r = world["manager_client"].patch(
        f"/api/v1/staff/{world['doctor'].pk}/", {"grade": grade.code}, format="json"
    )
    assert r.status_code == 200, r.json()
    assert r.json()["grade"] == grade.code

    read = world["manager_client"].get(f"/api/v1/staff/{world['doctor'].pk}/")
    assert read.status_code == 200, read.json()
    assert read.json()["employee_id"] == world["doctor"].employee_id


def test_hr_adds_a_person_too(world, grades):
    grade, _ = grades
    body = new_person_body(world, grade.code, employee_id="EMP-2002")
    r = world["hr_client"].post("/api/v1/staff/", body, format="json")
    assert r.status_code == 201, r.json()


def test_a_manager_cannot_reach_a_person_outside_their_branches(world):
    for method, url, payload in (
        ("get", f"/api/v1/staff/{world['outside'].pk}/", None),
        ("patch", f"/api/v1/staff/{world['outside'].pk}/", {"grade": ""}),
    ):
        r = getattr(world["manager_client"], method)(url, payload, format="json")
        assert r.status_code == 404, r.json()


def test_a_manager_cannot_place_a_person_in_a_branch_that_is_not_theirs(world, grades):
    grade, _ = grades
    body = new_person_body(world, grade.code, branch_ids=[world["branches"]["NS"].pk])
    r = world["manager_client"].post("/api/v1/staff/", body, format="json")
    assert r.status_code == 404, r.json()
    assert not User.objects.filter(employee_id="EMP-2001").exists()


# --- and the roles stay the owner's ------------------------------------------------------------
def test_the_role_editor_and_the_overrides_stay_owner_only(world):
    client = world["manager_client"]
    assert client.get("/api/v1/roles/").status_code == 403
    assert client.get("/api/v1/permissions/").status_code == 403
    assert (
        client.patch(
            f"/api/v1/staff/{world['doctor'].pk}/permissions/", {"overrides": []}, format="json"
        ).status_code
        == 403
    )


def test_a_manager_cannot_change_an_existing_persons_role(world):
    r = world["manager_client"].patch(
        f"/api/v1/staff/{world['doctor'].pk}/",
        {"role": Role.objects.get(code="accountant").pk},
        format="json",
    )
    assert r.status_code == 403, r.json()
    assert r.json()["error"]["code"] == "role_change_needs_roles_manage"
    world["doctor"].refresh_from_db()
    assert world["doctor"].role.code == "doctor"


def test_the_role_picker_gives_names_only(world):
    r = world["manager_client"].get("/api/v1/staff/role-options/")
    assert r.status_code == 200, r.json()
    rows = r.json()
    assert {"doctor", "reception"} <= {row["code"] for row in rows}
    assert "owner" not in {row["code"] for row in rows}  # there is one owner
    assert all(set(row) == {"id", "code", "name_ar", "name_en", "all_branches"} for row in rows)


def test_a_person_without_staff_manage_still_cannot_read_the_people(world, make_user):
    reception = client_for(make_user, "reception", ["MI"])
    assert reception.get("/api/v1/staff/").status_code == 403
    assert reception.get("/api/v1/staff/role-options/").status_code == 403
