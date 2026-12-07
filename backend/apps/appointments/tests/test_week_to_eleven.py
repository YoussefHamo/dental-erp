"""appointments/0011 raises a saved week that closes early to 23:00 (Youssef, 7 Dec)."""

from __future__ import annotations

import importlib
from datetime import time

import pytest
from django.apps import apps as live_apps

from apps.appointments.models import BranchHours, DoctorHours
from apps.appointments.tests.helpers import give_hours
from apps.core.models import Branch

pytestmark = pytest.mark.django_db

raise_the_week = importlib.import_module(
    "apps.appointments.migrations.0011_week_to_eleven"
).raise_the_week


def test_an_eight_pm_week_becomes_eleven_pm_for_branch_and_doctor(make_user):
    branch = Branch.objects.get(code="MI")
    doctor = make_user("doctor", ["MI"])
    BranchHours.objects.create(
        branch=branch, weekday=0, open_time=time(9, 0), close_time=time(20, 0)
    )
    give_hours(doctor, end=(20, 0), weekdays=[0])
    raise_the_week(live_apps, None)
    assert BranchHours.objects.get(branch=branch, weekday=0).close_time == time(23, 0)
    assert DoctorHours.objects.get(doctor=doctor, weekday=0).end_time == time(23, 0)


def test_a_midnight_close_and_a_later_close_are_left_alone(make_user):
    branch = Branch.objects.get(code="MI")
    doctor = make_user("doctor", ["MI"])
    BranchHours.objects.create(
        branch=branch, weekday=1, open_time=time(9, 0), close_time=time(0, 0)
    )
    give_hours(doctor, end=(0, 0), weekdays=[1])
    raise_the_week(live_apps, None)
    assert BranchHours.objects.get(branch=branch, weekday=1).close_time == time(0, 0)
    assert DoctorHours.objects.get(doctor=doctor, weekday=1).end_time == time(0, 0)


def test_a_day_the_branch_never_opened_stays_closed(make_user):
    branch = Branch.objects.get(code="MI")
    BranchHours.objects.create(
        branch=branch, weekday=0, open_time=time(9, 0), close_time=time(20, 0)
    )
    raise_the_week(live_apps, None)
    assert BranchHours.objects.filter(branch=branch).count() == 1
