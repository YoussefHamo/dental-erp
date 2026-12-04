"""Spec 04 through the permission layer (S3b): completion and plan writing are grantable.

The doctor role holds both by default, so nothing moves for anyone who has not been granted them.
The grade that prices a completed procedure is the completing person's grade (MONEY-RULES 27), and
the entry's doctor is whoever recorded or completed it while holding a billing row.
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


def test_a_granted_person_with_no_grade_is_refused(world, record):
    entry_id = record()
    grant(world, world["users"]["manager"], "chart.complete")
    r = complete(world, entry_id)
    assert r.status_code == 409, r.content
    assert r.json()["error"]["code"] == "no_grade"
    # nothing half-done: the status never moved
    assert ToothEntry.objects.get(pk=entry_id).status == "planned"


def test_the_owner_reaches_the_grade_check_instead_of_a_role_check(world, record):
    """The owner holds every permission (S3), so the refusal is the missing grade, not the role."""
    entry_id = record()
    r = world["c"]["owner"].patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )
    assert r.status_code == 409, r.content
    assert r.json()["error"]["code"] == "no_grade"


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
