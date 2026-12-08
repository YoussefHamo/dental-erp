"""Spec 04 through the permission layer (S3b): completion and plan writing are grantable.

The doctor role holds both by default, so nothing moves for anyone who has not been granted them.
The grade that prices a completed procedure is the doctor's grade (MONEY-RULES 27): the completing
person's when that person is a billing doctor, otherwise the grade of the doctor already recorded on
the entry, and a row with neither refuses with `doctor_required`. The entry's doctor is whoever
recorded or completed it while holding a billing row.
"""

from __future__ import annotations

import pytest

from apps.billing.models import DoctorBilling
from apps.chart.models import ToothEntry, TreatmentPlan

pytestmark = pytest.mark.django_db


@pytest.fixture
def record(world, priced_type):
    """The manager records a planned procedure: the branch manager holds `chart.write`."""

    def _record(tooth: str = "16") -> int:
        r = world["c"]["manager"].post(
            f"/api/v1/patients/{world['patient']}/chart/entries/",
            {
                "dentition": "permanent",
                "tooth": tooth,
                "procedure_type": priced_type.pk,
                "status": "planned",
            },
            format="json",
        )
        assert r.status_code == 201, r.content
        return r.json()["id"]

    return _record


@pytest.fixture
def billing_manager(world):
    """The branch manager set up as a billing doctor, at the consultant grade."""
    DoctorBilling.objects.create(
        doctor=world["users"]["manager"], grade=world["consultant"].billing.grade
    )
    return world["users"]["manager"]


def grant(world, staff, codename: str) -> None:
    """The owner grants one permission to one person, through the Settings screen."""
    r = world["c"]["owner"].patch(
        f"/api/v1/staff/{staff.pk}/permissions/",
        {"overrides": [{"codename": codename, "effect": "grant"}]},
        format="json",
    )
    assert r.status_code == 200, r.json()


def complete(world, entry_id):
    return world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )


def test_completing_is_the_doctors_by_default(world, record):
    r = complete(world, record())
    assert r.status_code == 403, r.content
    assert r.json()["error"]["code"] == "permission_denied"


def test_a_granted_billing_manager_completes_under_their_own_grade(world, record, billing_manager):
    """The consultant row prices it at 1200.00, not the specialist 3000.00 on the type's price."""
    entry_id = record()
    grant(world, billing_manager, "chart.complete")
    r = complete(world, entry_id)
    assert r.status_code == 200, r.content
    entry = ToothEntry.objects.get(pk=entry_id)
    assert entry.completed_by_id == billing_manager.pk
    assert entry.doctor_id == billing_manager.pk  # nobody was recorded, so the completer is it
    assert entry.gross_pt == 120_000


def test_a_completer_with_no_grade_and_no_doctor_on_the_row_is_refused(world, record):
    """Neither side is a billing doctor: nobody's grade prices it, so the desk names one first.

    Youssef, 07:53: the price is worked out on the doctor's grade and the profit lands with that
    doctor, so a row with no doctor is refused rather than priced at nothing.
    """
    entry_id = record()
    grant(world, world["users"]["manager"], "chart.complete")
    r = complete(world, entry_id)
    assert r.status_code == 409, r.content
    assert r.json()["error"]["code"] == "doctor_required"
    # nothing half-done: the status never moved
    assert ToothEntry.objects.get(pk=entry_id).status == "planned"


def test_the_owner_reaches_the_grade_check_instead_of_a_role_check(world, record):
    """The owner holds every permission (S3), so the refusal is the missing doctor, not the role."""
    entry_id = record()
    r = world["c"]["owner"].patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )
    assert r.status_code == 409, r.content
    assert r.json()["error"]["code"] == "doctor_required"


def test_a_recorded_doctors_grade_prices_an_owners_completion(world, priced_type):
    """The doctor who did the work owns the price and the profit, whoever presses complete.

    Youssef, 07:53. The owner has no grade of his own and used to die on `no_grade` here.
    """
    doctor = world["doctor"]
    recorded = world["c"]["doctor"].post(
        f"/api/v1/patients/{world['patient']}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": priced_type.pk,
            "status": "planned",
        },
        format="json",
    )
    assert recorded.status_code == 201, recorded.content
    entry_id = recorded.json()["id"]
    assert ToothEntry.objects.get(pk=entry_id).doctor_id == doctor.pk

    r = world["c"]["owner"].patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )
    assert r.status_code == 200, r.content
    entry = ToothEntry.objects.get(pk=entry_id)
    assert entry.gross_pt == 300_000  # the specialist grade the doctor holds, not the owner's
    assert entry.doctor_id == doctor.pk  # a recorded doctor is never overwritten
    assert entry.completed_by_id == world["users"]["owner"].pk


def test_writing_a_plan_is_the_doctors_by_default(world, billing_manager):
    r = world["c"]["manager"].post(
        f"/api/v1/patients/{world['patient']}/plans/", {"title": "خطة"}, format="json"
    )
    assert r.status_code == 403, r.content


def test_writing_a_plan_is_grantable(world, billing_manager):
    grant(world, billing_manager, "plans.write")
    r = world["c"]["manager"].post(
        f"/api/v1/patients/{world['patient']}/plans/", {"title": "خطة"}, format="json"
    )
    assert r.status_code == 201, r.content
    plan = TreatmentPlan.objects.get(pk=r.json()["id"])
    assert plan.doctor_id == billing_manager.pk


def test_a_granted_plan_writer_who_is_not_a_billing_doctor_has_no_doctor(world, billing_manager):
    other = world["users"]["reception2"]
    grant(world, other, "plans.write")
    r = world["c"]["reception2"].post(
        f"/api/v1/patients/{world['patient']}/plans/", {"title": "خطة"}, format="json"
    )
    assert r.status_code == 201, r.content
    plan = TreatmentPlan.objects.get(pk=r.json()["id"])
    assert plan.doctor_id is None
