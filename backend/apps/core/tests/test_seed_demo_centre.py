"""The demo centre's live rules: no password rewritten, nothing doubled, and money never removed.

The command is the one the owner runs on the live host, so what it must never do matters more than
what it builds: an account that already exists keeps the password its holder knows, running it
twice leaves the same centre behind, a purge takes the demo away without touching the ledger, and
a run that fails halfway writes nothing at all.

Every test runs the live path on one branch. The command walks every branch it is given and the
shape of the day is the same in each, so one branch is the same test as six in a fraction of the
time.
"""

from __future__ import annotations

import io
from datetime import date

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.appointments.models import (
    Appointment,
    BranchHours,
    Clinic,
    Counter,
    CounterClinic,
    DoctorHours,
)
from apps.billing.models import (
    DoctorGrade,
    Invoice,
    InvoiceLine,
    Payment,
    Procedure,
    ProcedurePrice,
    RefundRequest,
)
from apps.chart.models import ToothEntry
from apps.core.errors import DomainError
from apps.core.models import Role, User
from apps.insurance.models import ApprovalRequest, Company
from apps.patients.models import Patient

PASSWORD = "local-demo-passphrase-1"
# What a person's own password looks like: not the demo one, and not known to the command.
THEIRS = "the-one-they-chose-42"
BRANCH = "MI"


def _env(monkeypatch):
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", PASSWORD)
    monkeypatch.setattr(
        "apps.core.management.commands.seed_demo_centre.BRANCHES",
        (BRANCH,),
    )


def run(monkeypatch, **options):
    """One run of the live path, on one branch, at the smallest patient count it accepts."""
    _env(monkeypatch)
    out = io.StringIO()
    call_command(
        "seed_demo_centre",
        live=True,
        patients_per_branch=12,
        stdout=out,
        **options,
    )
    return out.getvalue()


def purge(monkeypatch):
    _env(monkeypatch)
    out = io.StringIO()
    call_command("seed_demo_centre", live=True, purge=True, stdout=out)
    return out.getvalue()


def counts() -> dict[str, int]:
    return {
        "accounts": User.objects.filter(employee_id__startswith="EMP-").count(),
        "patients": Patient.objects.count(),
        "appointments": Appointment.objects.count(),
        "invoices": Invoice.objects.count(),
        "approvals": ApprovalRequest.objects.count(),
        "refunds": RefundRequest.objects.count(),
        # The furniture a purge takes and a rebuild has to bring back: a branch whose doctors sit
        # in a clinic no screen shows is the failure this list is here to catch.
        "clinics": Clinic.objects.filter(branch__code=BRANCH).count(),
        "counters": Counter.objects.filter(branch__code=BRANCH).count(),
        "counter clinics": CounterClinic.objects.filter(counter__branch__code=BRANCH).count(),
        "doctor hours": DoctorHours.objects.filter(branch__code=BRANCH).count(),
    }


def ledger() -> dict[str, int]:
    """The money rows a purge must not touch."""
    return {
        "invoices": Invoice.objects.count(),
        "invoice lines": InvoiceLine.objects.count(),
        "payments": Payment.objects.count(),
        "refund requests": RefundRequest.objects.count(),
        "chart entries": ToothEntry.objects.count(),
    }


def test_an_account_that_already_exists_keeps_its_password(seeded, monkeypatch):
    # The live host already has its people. The command creates what is missing and must leave
    # every account it finds alone - a reset here would sign a receptionist out of her own work.
    existing = User.objects.create_user(
        employee_id=f"EMP-{BRANCH}-REC",
        password=THEIRS,
        full_name="منى عبد الله",
        role=Role.objects.get(code="reception"),
    )

    run(monkeypatch)

    existing.refresh_from_db()
    assert existing.check_password(THEIRS)
    assert not existing.check_password(PASSWORD)


def test_a_second_run_creates_nothing(seeded, monkeypatch):
    run(monkeypatch)
    first = counts()
    # The run has to have made a centre, or "the same twice" would be the same nothing twice.
    assert first["patients"] == 12
    assert first["invoices"] >= 4
    assert first["approvals"] == 6
    assert first["refunds"] >= 4

    run(monkeypatch)

    assert counts() == first


def test_the_branch_holds_every_role_and_its_week(seeded, monkeypatch):
    run(monkeypatch)

    held = set(
        User.objects.filter(
            branches__code=BRANCH, employee_id__startswith=f"EMP-{BRANCH}-"
        ).values_list("role__code", flat=True)
    )
    # Every role the roles screen defines except the owner, who is one person over all branches.
    assert held == {
        "accountant",
        "branch_manager",
        "doctor",
        "hr",
        "insurance_auditor",
        "reception",
        "warehouse",
    }
    # A branch with no saved week is open around the clock, which is what an empty grid reads as.
    week = BranchHours.objects.filter(branch__code=BRANCH)
    assert week.count() == 7
    assert {(row.open_time.hour, row.close_time.hour) for row in week} == {(9, 23)}


def test_a_purge_takes_the_day_and_leaves_the_money(seeded, monkeypatch):
    run(monkeypatch)
    built = counts()
    money = ledger()
    # A purge that leaves no money behind would pass the rest of this test by having nothing to
    # compare, so the ledger has to be real before the purge is asked to respect it.
    assert money["payments"] > 0 and money["invoices"] > 0

    report = purge(monkeypatch)

    assert Patient.objects.count() == 0
    assert Appointment.objects.count() == 0
    assert ApprovalRequest.objects.count() == 0
    # The refund queue names the money, so it stays with it; the ledger comparison below is what
    # holds it to the same numbers it had before the purge.
    assert ledger() == money
    # It says what it left, row type by row type, rather than only that it left something.
    for label in ("invoices", "invoice lines", "payments", "refund requests", "chart entries"):
        assert f"{label} (money is never removed)" in report

    run(monkeypatch)

    # The same people and the same day come back, and the ledger is still where it was: the chart
    # entries a purge leaves are found again, so a rebuild does not bill the same work twice.
    assert counts() == built
    assert ledger() == money

    # A second purge on a centre that is already gone is a no-op, not a failure.
    purge(monkeypatch)
    assert Patient.objects.count() == 0
    assert ledger() == money


def test_a_run_that_fails_writes_nothing(seeded, monkeypatch):
    def refused(**kwargs):
        raise DomainError("the demo was refused on purpose", code="demo_refused")

    monkeypatch.setattr(
        "apps.core.management.commands.seed_demo_centre.patient_service.create_patient",
        refused,
    )

    with pytest.raises(CommandError):
        run(monkeypatch)

    assert counts() == {
        "accounts": 0,
        "patients": 0,
        "appointments": 0,
        "invoices": 0,
        "approvals": 0,
        "refunds": 0,
        "clinics": 0,
        "counters": 0,
        "counter clinics": 0,
        "doctor hours": 0,
    }
    assert ledger() == {
        "invoices": 0,
        "invoice lines": 0,
        "payments": 0,
        "refund requests": 0,
        "chart entries": 0,
    }


def test_a_gap_in_a_company_price_list_costs_its_patient_not_the_day(seeded, monkeypatch):
    """His price list is his: a gap in it costs that company's patient one completion, nothing more.

    Live, مجموعة الدلتا الصحية had twelve rows that were not the full six by two, and the build
    refused on تاج زيركون with nothing written. The rule the demo owes him instead: the visit keeps
    its patient, its appointment and its planned procedure, the completion and its money go to a
    payer that can price it, the branch still gets its day, and the missing key is never written to
    his list.
    """
    _env(monkeypatch)
    # The procedures and the centre's cash list come first: a company's own list is rows against
    # procedures that already exist.
    call_command("seed_demo_billing", verbosity=0)
    company = Company.objects.create(
        name="مجموعة الدلتا الصحية", kind="price_list", share_percent_bp=None
    )
    unpriced = Procedure.objects.get(code="CROWN-ZR")
    grades = list(DoctorGrade.objects.all())
    for procedure in Procedure.objects.exclude(pk=unpriced.pk):
        for grade in grades:
            ProcedurePrice.objects.create(
                procedure=procedure,
                grade=grade,
                branch=None,
                company=company,
                amount_pt=300_000,
                effective_from=date(2025, 6, 1),
            )
    his_rows = ProcedurePrice.objects.filter(company=company).count()
    assert his_rows == 10  # six procedures by two grades, less the two keys he never set

    run(monkeypatch)

    # The build finished and the branch still has the work and the money it is here to show.
    assert ToothEntry.objects.filter(status="completed").count() > 0
    assert Invoice.objects.count() > 0
    theirs = Patient.objects.filter(company=company)
    assert Appointment.objects.filter(patient__in=theirs, status="done").exists()
    # The procedure it cannot price was not completed for its patient...
    assert not ToothEntry.objects.filter(
        patient__in=theirs,
        status="completed",
        procedure_type__billing_procedure=unpriced,
    ).exists()
    # ...and its key is still missing from his list: the demo never adds a price that is his.
    assert ProcedurePrice.objects.filter(company=company).count() == his_rows
    assert not ProcedurePrice.objects.filter(company=company, procedure=unpriced).exists()
