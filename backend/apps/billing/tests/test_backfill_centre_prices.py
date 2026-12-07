"""The centre twin of a company price: inserted, never edited, never guessed.

A price-list company is priced from its own rows only, and a branch with no row of its own
charges the centre row. A company priced on one branch and nowhere at the centre leaves every
other branch unable to price its patients, so this command copies each branch row to the centre.
What it must never do matters as much: overwrite a centre price the owner set, touch a branch row
he has, or invent a centre amount the branches disagree about.
"""

from __future__ import annotations

import io
from datetime import date

import pytest
from django.core.management import call_command

from apps.billing.models import DoctorBilling, ProcedurePrice
from apps.core.models import AuditLog, Branch
from apps.insurance.models import Company

pytestmark = pytest.mark.django_db

ON = date(2026, 1, 1)
AMOUNT = 85_000


def price_list_company() -> Company:
    return Company.objects.create(name="شركة قائمة أسعار", kind="price_list", share_percent_bp=None)


def branch_row(company, procedure_id, grade, branch, amount_pt=AMOUNT, on=ON):
    return ProcedurePrice.objects.create(
        company=company,
        procedure_id=procedure_id,
        grade=grade,
        branch=branch,
        amount_pt=amount_pt,
        effective_from=on,
    )


def run(owner, *args):
    out = io.StringIO()
    call_command("backfill_centre_prices", "--as", owner.employee_id, *args, stdout=out)
    return out.getvalue()


def centre_rows(company):
    return ProcedurePrice.objects.filter(company=company, branch__isnull=True)


def specialist(world):
    return DoctorBilling.objects.get(doctor=world["doctor"]).grade


def test_a_branch_company_price_gets_its_centre_twin(seeded, world):
    company = price_list_company()
    grade = specialist(world)
    branch_row(company, world["procs"]["FILL"], grade, world["branch"])
    branch_row(company, world["procs"]["RCT"], grade, world["branch"], amount_pt=160_000)

    report = run(world["users"]["owner"])

    twins = centre_rows(company).order_by("procedure__code")
    assert [(r.procedure.code, r.grade_id, r.amount_pt, r.effective_from) for r in twins] == [
        ("FILL", grade.pk, 85_000, ON),
        ("RCT", grade.pk, 160_000, ON),
    ]
    # The branch rows he had are still there, unchanged, and still the only ones on a branch.
    assert ProcedurePrice.objects.filter(company=company, branch__isnull=False).count() == 2
    assert "added 2 centre rows, skipped 0" in report
    # The row carries the audit trail a price added on the prices screen carries.
    assert (
        AuditLog.objects.filter(
            object_type="procedure_price", actor=world["users"]["owner"]
        ).count()
        == 2
    )

    # A second run adds nothing: the keys are there.
    again = run(world["users"]["owner"])
    assert centre_rows(company).count() == 2
    assert "added 0 centre rows, skipped 2" in again


def test_a_centre_price_he_already_set_is_left_exactly_as_it_is(seeded, world):
    company = price_list_company()
    grade = specialist(world)
    branch_row(company, world["procs"]["FILL"], grade, world["branch"], amount_pt=85_000)
    his = ProcedurePrice.objects.create(
        company=company,
        procedure_id=world["procs"]["FILL"],
        grade=grade,
        branch=None,
        amount_pt=99_000,
        effective_from=ON,
    )

    report = run(world["users"]["owner"])

    assert centre_rows(company).count() == 1
    his.refresh_from_db()
    assert his.amount_pt == 99_000
    assert "added 0 centre rows, skipped 1" in report


def test_branches_that_disagree_are_reported_not_guessed(seeded, world):
    company = price_list_company()
    grade = specialist(world)
    branch_row(company, world["procs"]["FILL"], grade, world["branch"], amount_pt=85_000)
    branch_row(company, world["procs"]["FILL"], grade, Branch.objects.get(code="SM"), 92_000)

    report = run(world["users"]["owner"])

    assert centre_rows(company).count() == 0
    assert "1 keys skipped: the branches disagree" in report
    assert "MI 850.00" in report and "SM 920.00" in report


def test_a_dry_run_writes_nothing(seeded, world):
    company = price_list_company()
    grade = specialist(world)
    branch_row(company, world["procs"]["FILL"], grade, world["branch"])

    report = run(world["users"]["owner"], "--dry-run")

    assert centre_rows(company).count() == 0
    assert "would add 1 centre rows" in report


def test_a_company_he_deleted_by_hand_does_not_abort_the_run(seeded, world):
    """A deleted company keeps its price rows, and the run must not stop halfway on one.

    The insert looks the company up among the live ones and refuses a stranger, so a hand-deleted
    company with branch prices used to abort the whole command (reviewer, 7 Dec).
    """
    company = price_list_company()
    grade = specialist(world)
    branch_row(company, world["procs"]["FILL"], grade, world["branch"])
    Company.objects.filter(pk=company.pk).update(is_deleted=True)

    report = run(world["users"]["owner"])

    assert centre_rows(company).count() == 0
    assert "done:" in report
