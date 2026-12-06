"""Adding a person, moving their role and branches, and passwords (spec 03-roles, spec 05).

Every refusal is checked for its code and for writing nothing.
"""

from __future__ import annotations

from datetime import time, timedelta

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment, DoctorHours, Status
from apps.appointments.tests.helpers import new_patient
from apps.billing.models import Shift
from apps.core.errors import InvariantViolation, NotFoundInBranch, ValidationFailed
from apps.core.models import AuditLog, Branch, Role, User
from apps.core.services import staff as service
from apps.patients.models import Patient
from apps.patients.tests.helpers import client_for

GOOD_PASSWORD = "StrongPass!2345"


@pytest.fixture
def world(make_user, seeded):
    branches = list(Branch.objects.filter(is_deleted=False)[:2])
    assert len(branches) == 2
    owner = make_user("owner", [branches[0].code, branches[1].code])
    doctor = make_user("doctor", [branches[0].code])
    return {
        "owner": owner,
        "doctor": doctor,
        "manager": make_user("branch_manager", [branches[0].code]),
        "branch": branches[0],
        "other": branches[1],
        "make_user": make_user,
        "owner_client": client_for(make_user, "owner", [branches[0].code, branches[1].code]),
        "manager_client": client_for(make_user, "branch_manager", [branches[0].code]),
    }


def create(world, **over):
    body = {
        "employee_id": "EMP-9001",
        "full_name": "سارة محمد",
        "role_id": Role.objects.get(code="reception").pk,
        "branch_ids": [world["branch"].pk],
        "password": GOOD_PASSWORD,
    }
    body.update(over)
    return service.create_staff(user=world["owner"], **body)


# --- adding a person -------------------------------------------------------------------------
def test_a_new_person_starts_with_a_temporary_password(world):
    person = create(world, email="sara@clinic.test")
    assert person.must_change_password is True
    assert person.check_password(GOOD_PASSWORD)
    assert list(person.branches.values_list("code", flat=True)) == [world["branch"].code]
    assert AuditLog.objects.filter(object_type="core.User", object_id=person.pk).exists()


def test_the_login_payload_says_the_password_must_change(world):
    from apps.core.api.serializers import MeOutSerializer

    person = create(world)
    assert MeOutSerializer(person).data["must_change_password"] is True
    person.must_change_password = False
    assert MeOutSerializer(person).data["must_change_password"] is False


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"employee_id": ""}, "employee_incomplete"),
        ({"full_name": ""}, "employee_incomplete"),
        ({"employee_id": "EMP-9001", "email": "x@y.test"}, "employee_id_taken"),
        ({"role_id": 999999}, "unknown_role"),
        ({"branch_ids": []}, "branches_required"),
        ({"branch_ids": [999999]}, "unknown_branch"),
        ({"password": "123"}, "weak_password"),
        ({"grade_code": "nope"}, "unknown_grade"),
    ],
)
def test_a_bad_new_person_is_refused_and_nobody_is_created(world, over, code):
    if over.get("employee_id") == "EMP-9001":
        create(world, email="first@clinic.test")
    before = User.objects.count()
    with pytest.raises(ValidationFailed) as caught:
        create(world, **over)
    assert caught.value.code == code
    assert User.objects.count() == before


def test_the_owner_role_cannot_be_handed_out(world):
    with pytest.raises(InvariantViolation) as caught:
        create(world, role_id=Role.objects.get(code="owner").pk)
    assert caught.value.code == "owner_role"
    assert not User.objects.filter(employee_id="EMP-9001").exists()


# --- moving a role and branches ---------------------------------------------------------------
def open_shift(world, branch=None):
    return Shift.objects.create(
        user=world["doctor"],
        branch=branch or world["branch"],
        opened_at=timezone.now(),
        created_by=world["doctor"],
    )


def future_appointment(world, branch=None):
    patient = Patient.objects.get(pk=new_patient(world["make_user"]))
    return Appointment.objects.create(
        patient=patient,
        doctor=world["doctor"],
        branch=branch or world["branch"],
        start=timezone.now() + timedelta(days=1),
        end=timezone.now() + timedelta(days=1, minutes=30),
        status=Status.BOOKED,
        created_by=world["owner"],
    )


def test_an_open_shift_refuses_a_role_change_and_writes_nothing(world):
    open_shift(world)
    before = world["doctor"].role_id
    with pytest.raises(InvariantViolation) as caught:
        service.assign(
            user=world["owner"],
            staff_id=world["doctor"].pk,
            changes={"role": Role.objects.get(code="reception").pk},
        )
    assert caught.value.code == "open_shift_blocks_role"
    assert world["doctor"].full_name in caught.value.message
    world["doctor"].refresh_from_db()
    assert world["doctor"].role_id == before


def test_an_open_shift_refuses_losing_its_branch_and_writes_nothing(world):
    open_shift(world)
    with pytest.raises(InvariantViolation) as caught:
        service.assign(user=world["owner"], staff_id=world["doctor"].pk, changes={"branches": []})
    assert caught.value.code == "open_shift_in_branch"
    assert list(world["doctor"].branches.values_list("pk", flat=True)) == [world["branch"].pk]


def test_a_future_appointment_refuses_losing_the_branch_and_writes_nothing(world):
    future_appointment(world)
    with pytest.raises(InvariantViolation) as caught:
        service.assign(user=world["owner"], staff_id=world["doctor"].pk, changes={"branches": []})
    assert caught.value.code == "future_appointments_in_branch"
    assert "appointment" in caught.value.message
    assert list(world["doctor"].branches.values_list("pk", flat=True)) == [world["branch"].pk]


def test_the_only_doctor_in_a_clinic_refuses_losing_the_branch_and_writes_nothing(world):
    DoctorHours.objects.create(
        doctor=world["doctor"],
        branch=world["branch"],
        weekday=0,
        start_time=time(9, 0),
        end_time=time(17, 0),
        clinic_number=5,
        created_by=world["owner"],
    )
    with pytest.raises(InvariantViolation) as caught:
        service.assign(user=world["owner"], staff_id=world["doctor"].pk, changes={"branches": []})
    assert caught.value.code == "sole_clinic_doctor_in_branch"
    assert "clinic 5" in caught.value.message
    assert list(world["doctor"].branches.values_list("pk", flat=True)) == [world["branch"].pk]


def test_two_clinics_that_share_a_number_are_two_clinics(world):
    """عيادة 1 بيدو and عيادة 1 كبار both number 1; a colleague in one is no cover for the other."""
    from apps.appointments.models import Clinic

    pedo = Clinic.objects.create(branch=world["branch"], name_ar="عيادة 1 بيدو", sort_order=1)
    adults = Clinic.objects.create(branch=world["branch"], name_ar="عيادة 1 كبار", sort_order=2)
    other = world["make_user"]("doctor", [world["branch"].code])
    for doctor, clinic in ((world["doctor"], pedo), (other, adults)):
        DoctorHours.objects.create(
            doctor=doctor,
            branch=world["branch"],
            weekday=0,
            start_time=time(9, 0),
            end_time=time(17, 0),
            clinic_number=1,
            clinic=clinic,
            created_by=world["owner"],
        )
    with pytest.raises(InvariantViolation) as caught:
        service.assign(user=world["owner"], staff_id=world["doctor"].pk, changes={"branches": []})
    assert caught.value.code == "sole_clinic_doctor_in_branch"
    assert "عيادة 1 بيدو" in caught.value.message
    assert list(world["doctor"].branches.values_list("pk", flat=True)) == [world["branch"].pk]

    # A second doctor in the same clinic is what lets the branch go.
    third = world["make_user"]("doctor", [world["branch"].code])
    DoctorHours.objects.create(
        doctor=third,
        branch=world["branch"],
        weekday=0,
        start_time=time(9, 0),
        end_time=time(17, 0),
        clinic_number=1,
        clinic=pedo,
        created_by=world["owner"],
    )
    moved = service.assign(
        user=world["owner"],
        staff_id=world["doctor"].pk,
        changes={"branches": [world["other"].pk]},
    )
    assert list(moved.branches.values_list("pk", flat=True)) == [world["other"].pk]


def test_a_second_doctor_in_the_same_clinic_lets_the_branch_go(world):
    other = world["make_user"]("doctor", [world["branch"].code])
    for doctor in (world["doctor"], other):
        DoctorHours.objects.create(
            doctor=doctor,
            branch=world["branch"],
            weekday=0,
            start_time=time(9, 0),
            end_time=time(17, 0),
            clinic_number=5,
            created_by=world["owner"],
        )
    moved = service.assign(
        user=world["owner"],
        staff_id=world["doctor"].pk,
        changes={"branches": [world["other"].pk]},
    )
    assert list(moved.branches.values_list("pk", flat=True)) == [world["other"].pk]


# --- passwords --------------------------------------------------------------------------------
def test_the_owner_resets_a_password_to_a_temporary_one(world):
    person = service.reset_password(
        user=world["owner"], staff_id=world["doctor"].pk, password="TempPass!2345"
    )
    assert person.must_change_password is True
    assert person.check_password("TempPass!2345")


def test_a_manager_resets_a_password_inside_their_own_branch(world):
    person = service.reset_password(
        user=world["manager"], staff_id=world["doctor"].pk, password="TempPass!2345"
    )
    assert person.must_change_password is True


def test_a_manager_cannot_reach_a_person_outside_their_branches(world):
    outside = world["make_user"]("doctor", [world["other"].code])
    with pytest.raises(NotFoundInBranch):
        service.reset_password(user=world["manager"], staff_id=outside.pk, password="TempPass!2345")


def test_resetting_the_owners_password_is_refused(world):
    with pytest.raises(InvariantViolation) as caught:
        service.reset_password(
            user=world["manager"], staff_id=world["owner"].pk, password="TempPass!2345"
        )
    assert caught.value.code == "owner_password"


def test_resetting_your_own_password_from_the_staff_screen_is_refused(world):
    with pytest.raises(InvariantViolation) as caught:
        service.reset_password(
            user=world["owner"], staff_id=world["owner"].pk, password="TempPass!2345"
        )
    assert caught.value.code == "own_password"


def test_a_weak_temporary_password_is_refused_and_the_old_one_still_works(world):
    world["doctor"].set_password(GOOD_PASSWORD)
    world["doctor"].save()
    with pytest.raises(ValidationFailed) as caught:
        service.reset_password(user=world["owner"], staff_id=world["doctor"].pk, password="123")
    assert caught.value.code == "weak_password"
    world["doctor"].refresh_from_db()
    assert world["doctor"].check_password(GOOD_PASSWORD)
    assert world["doctor"].must_change_password is False


def test_a_person_changes_their_own_password(world):
    person = world["doctor"]
    person.set_password(GOOD_PASSWORD)
    person.must_change_password = True
    person.save()
    service.change_own_password(
        user=person, current_password=GOOD_PASSWORD, new_password="Another!2345"
    )
    person.refresh_from_db()
    assert person.check_password("Another!2345")
    assert person.must_change_password is False


@pytest.mark.parametrize(
    ("current", "new", "code"),
    [
        ("wrong-one", "Another!2345", "wrong_password"),
        (GOOD_PASSWORD, GOOD_PASSWORD, "same_password"),
        (GOOD_PASSWORD, "123", "weak_password"),
    ],
)
def test_a_bad_password_change_is_refused_and_changes_nothing(world, current, new, code):
    person = world["doctor"]
    person.set_password(GOOD_PASSWORD)
    person.save()
    with pytest.raises(ValidationFailed) as caught:
        service.change_own_password(user=person, current_password=current, new_password=new)
    assert caught.value.code == code
    person.refresh_from_db()
    assert person.check_password(GOOD_PASSWORD)


def test_the_api_changes_your_own_password_and_keeps_the_session(world):
    person = world["doctor"]
    person.set_password(GOOD_PASSWORD)
    person.must_change_password = True
    person.save()
    client = client_for(world["make_user"], "doctor", [world["branch"].code])
    client.force_authenticate(person)

    refused = client.post(
        "/api/v1/auth/password/",
        {"current_password": "wrong-one", "new_password": "Another!2345"},
        format="json",
    )
    assert refused.status_code == 400, refused.json()
    assert refused.json()["error"]["code"] == "wrong_password"

    changed = client.post(
        "/api/v1/auth/password/",
        {"current_password": GOOD_PASSWORD, "new_password": "Another!2345"},
        format="json",
    )
    assert changed.status_code == 200, changed.json()
    assert changed.json()["must_change_password"] is False

    person.refresh_from_db()
    assert person.check_password("Another!2345")

    # the same session is still signed in, so the person is not thrown back to the login screen
    still = client.get("/api/v1/auth/me/")
    assert still.status_code == 200, still.json()


def test_the_api_resets_and_changes_passwords(world):
    reset = world["owner_client"].post(
        f"/api/v1/staff/{world['doctor'].pk}/password/",
        {"password": "TempPass!2345"},
        format="json",
    )
    assert reset.status_code == 200, reset.json()
    assert reset.json()["must_change_password"] is True

    weak = world["owner_client"].post(
        f"/api/v1/staff/{world['doctor'].pk}/password/", {"password": "123"}, format="json"
    )
    assert weak.status_code == 400

    refused = world["manager_client"].post(
        f"/api/v1/staff/{world['owner'].pk}/password/",
        {"password": "TempPass!2345"},
        format="json",
    )
    assert refused.status_code in (403, 409)
