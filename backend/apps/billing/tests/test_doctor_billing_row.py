"""Every doctor gets the billing row that prices their work (MONEY-RULES 27, S4 fix)."""

from __future__ import annotations

import io

import pytest
from django.core.management import call_command

from apps.billing.models import DoctorBilling, DoctorGrade
from apps.billing.services.pricing import ensure_billing_row
from apps.core.models import User

pytestmark = pytest.mark.django_db


def run(name: str) -> None:
    call_command(name, stdout=io.StringIO())


def test_a_doctor_without_a_row_gets_the_default_grade(make_user):
    doctor = make_user("doctor", ["MI"])
    row = ensure_billing_row(doctor)
    assert row.grade.code == "specialist"
    assert DoctorBilling.objects.filter(doctor=doctor).count() == 1


def test_it_is_repeatable_and_never_overwrites_a_grade(make_user):
    doctor = make_user("doctor", ["MI"])
    consultant = DoctorGrade.objects.get(code="consultant")
    DoctorBilling.objects.create(doctor=doctor, grade=consultant)
    row = ensure_billing_row(doctor)
    assert row.grade.code == "consultant"
    assert DoctorBilling.objects.filter(doctor=doctor).count() == 1


def test_the_demo_users_seed_gives_every_doctor_a_billing_row(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    run("seed_demo_users")
    doctors = User.objects.filter(role__code="doctor")
    assert doctors.count() == 2
    for doctor in doctors:
        assert DoctorBilling.objects.filter(doctor=doctor).exists(), doctor.employee_id


def test_the_demo_schedule_seed_gives_its_doctors_a_billing_row(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    run("seed_demo_users")
    run("seed_demo_schedule")
    for doctor in User.objects.filter(role__code="doctor"):
        assert DoctorBilling.objects.filter(doctor=doctor).exists(), doctor.employee_id
