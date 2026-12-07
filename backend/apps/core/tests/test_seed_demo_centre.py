"""The demo centre's two live rules: no password is rewritten, and a second run adds nothing.

The command is the one the owner runs on the live host, so what it must never do matters more than
what it builds: an account that already exists keeps the password its holder knows, and running it
twice leaves the same centre behind instead of a second copy of the day.

Both tests run against one branch. The command walks every branch it is given, and the shape of
the day is the same in each, so one branch is the same test as six in a fraction of the time.
"""

from __future__ import annotations

import io

from django.core.management import call_command

from apps.appointments.models import Appointment, BranchHours
from apps.billing.models import Invoice, RefundRequest
from apps.core.models import Role, User
from apps.insurance.models import ApprovalRequest
from apps.patients.models import Patient

PASSWORD = "local-demo-passphrase-1"
# What a person's own password looks like: not the demo one, and not known to the command.
THEIRS = "the-one-they-chose-42"
BRANCH = "MI"


def run(monkeypatch, **options):
    """One run of the live path, on one branch, at the smallest patient count it accepts."""
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", PASSWORD)
    monkeypatch.setattr(
        "apps.core.management.commands.seed_demo_centre.BRANCHES",
        (BRANCH,),
    )
    out = io.StringIO()
    call_command(
        "seed_demo_centre",
        live=True,
        patients_per_branch=12,
        stdout=out,
        **options,
    )
    return out.getvalue()


def counts() -> dict[str, int]:
    return {
        "accounts": User.objects.filter(employee_id__startswith="EMP-").count(),
        "patients": Patient.objects.count(),
        "appointments": Appointment.objects.count(),
        "invoices": Invoice.objects.count(),
        "approvals": ApprovalRequest.objects.count(),
        "refunds": RefundRequest.objects.count(),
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
