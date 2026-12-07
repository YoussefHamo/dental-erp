"""Clinics as rows, counters as named groups of them, and the backfill that links the old numbers.

The migration is the risky half of this: DoctorHours is the booking model, and every existing week
has to come out of it pointing at a clinic without a screen changing.
"""

from __future__ import annotations

import importlib
from datetime import time

import pytest
from django.apps import apps as django_apps
from django.db import IntegrityError, transaction

from apps.appointments.models import Clinic, Counter, CounterClinic, DoctorHours
from apps.billing.models import Shift
from apps.core.models import Branch

backfill = importlib.import_module("apps.appointments.migrations.0007_clinics_and_counters")


@pytest.fixture
def branch(seeded):
    return Branch.objects.get(code="MI")


def hours(doctor, branch, number, weekday=0, deleted=False):
    row = DoctorHours.objects.create(
        doctor=doctor,
        branch=branch,
        weekday=weekday,
        start_time=time(9, 0),
        end_time=time(17, 0),
        clinic_number=number,
    )
    if deleted:
        row.delete()
    return row


def test_backfill_gives_every_used_number_a_clinic_and_links_every_row(make_user, branch):
    doctor = make_user("doctor", ["MI"])
    three = hours(doctor, branch, 3, weekday=0)
    seven = hours(doctor, branch, 7, weekday=1)
    gone = hours(doctor, branch, 9, weekday=2, deleted=True)
    assert DoctorHours.all_objects.exclude(clinic_number=None).filter(clinic=None).count() == 3

    backfill.backfill_clinics(django_apps, None)

    named = dict(Clinic.all_objects.filter(branch=branch).values_list("sort_order", "name_ar"))
    assert named == {3: "عيادة 3", 7: "عيادة 7", 9: "عيادة 9"}
    for row, number in ((three, 3), (seven, 7), (gone, 9)):
        row.refresh_from_db()
        assert row.clinic is not None and row.clinic.sort_order == number
        # The number the screens speak is untouched.
        assert row.clinic_number == number
    assert DoctorHours.all_objects.exclude(clinic_number=None).filter(clinic=None).count() == 0


def test_backfill_is_idempotent(make_user, branch):
    doctor = make_user("doctor", ["MI"])
    hours(doctor, branch, 2)
    backfill.backfill_clinics(django_apps, None)
    backfill.backfill_clinics(django_apps, None)
    assert Clinic.all_objects.filter(branch=branch, name_ar="عيادة 2").count() == 1


def test_backfill_leaves_a_row_with_no_number_alone(make_user, branch):
    doctor = make_user("doctor", ["MI"])
    row = DoctorHours.objects.create(
        doctor=doctor, branch=branch, weekday=0, start_time=time(9, 0), end_time=time(17, 0)
    )
    backfill.backfill_clinics(django_apps, None)
    row.refresh_from_db()
    assert row.clinic is None
    assert not Clinic.all_objects.filter(branch=branch).exists()


def test_a_clinic_name_is_unique_inside_a_branch_and_free_again_after_delete(branch, seeded):
    Clinic.objects.create(branch=branch, name_ar="عيادة 1 بيدو")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Clinic.objects.create(branch=branch, name_ar="عيادة 1 بيدو")
    # Two branches may both have a clinic called the same thing.
    other = Branch.objects.get(code="SM")
    Clinic.objects.create(branch=other, name_ar="عيادة 1 بيدو")
    # The name of a deleted clinic is free again, because the constraint is on live rows only.
    Clinic.objects.get(branch=branch, name_ar="عيادة 1 بيدو").delete()
    Clinic.objects.create(branch=branch, name_ar="عيادة 1 بيدو")


def test_a_clinic_can_sit_in_two_counters_in_its_own_order(branch, seeded):
    pedo = Clinic.objects.create(branch=branch, name_ar="عيادة 1 بيدو", sort_order=1)
    adults = Clinic.objects.create(branch=branch, name_ar="عيادة 1 كبار", sort_order=2)
    three = Clinic.objects.create(branch=branch, name_ar="عيادة 3", sort_order=3)
    pedo_counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    first = Counter.objects.create(branch=branch, name_ar="كونتر 1")
    CounterClinic.objects.create(counter=pedo_counter, clinic=pedo, position=0)
    CounterClinic.objects.create(counter=first, clinic=three, position=0)
    CounterClinic.objects.create(counter=first, clinic=pedo, position=1)
    CounterClinic.objects.create(counter=first, clinic=adults, position=2)

    assert [r.clinic.name_ar for r in pedo_counter.rows.order_by("position")] == ["عيادة 1 بيدو"]
    assert [r.clinic.name_ar for r in first.rows.order_by("position")] == [
        "عيادة 3",
        "عيادة 1 بيدو",
        "عيادة 1 كبار",
    ]
    # A clinic in two counters is one clinic.
    assert pedo.counters.count() == 2


def test_the_same_clinic_twice_in_one_counter_is_refused(branch, seeded):
    clinic = Clinic.objects.create(branch=branch, name_ar="عيادة 4")
    counter = Counter.objects.create(branch=branch, name_ar="كونتر 2")
    CounterClinic.objects.create(counter=counter, clinic=clinic)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            CounterClinic.objects.create(counter=counter, clinic=clinic)


def test_a_counter_name_is_unique_inside_a_branch(branch, seeded):
    Counter.objects.create(branch=branch, name_ar="كونتر 1")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Counter.objects.create(branch=branch, name_ar="كونتر 1")


def test_a_shift_records_its_counter_and_an_old_shift_has_none(make_user, branch, seeded):
    person = make_user("reception", ["MI"])
    counter = Counter.objects.create(branch=branch, name_ar="كونتر 1")
    old = Shift.objects.create(
        branch=branch,
        user=person,
        opened_at="2026-12-06T06:00:00Z",
        closed_at="2026-12-06T06:30:00Z",
    )
    new = Shift.objects.create(
        branch=branch, user=person, opened_at="2026-12-06T07:00:00Z", counter=counter
    )
    assert old.counter is None
    assert new.counter == counter
