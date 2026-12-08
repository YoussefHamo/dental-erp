"""The money on a chart row (Youssef, 8 Dec).

The row prints المبلغ، جزء الشركة، جزء المريض from the server, from the same tuple the colour is
read off. These tests read the chart through the API, because a test that builds the row itself
cannot tell whether the server sends the figures at all: a mutation that dropped the money from
every row passed the whole chart suite before this file existed.
"""

# ruff: noqa: F811  (fixtures reused from test_chart_queries are also test arguments)

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry
from apps.chart.tests.test_chart_queries import (  # noqa: F401  (reused helpers and fixtures)
    answered_entries,
    corporate_patient,
    ctype,
    world,
)
from apps.insurance.models import ApprovalStatus
from apps.insurance.services.approvals import claim_band, entry_money

pytestmark = pytest.mark.django_db


def piasters(text: str) -> int:
    whole, cents = text.replace(",", "").split(".")
    return int(whole) * 100 + int(cents)


def chart_rows(world, patient) -> list[dict]:
    r = world["c"]["reception"].get(f"/api/v1/patients/{patient.pk}/chart/")
    assert r.status_code == 200, r.json()
    return r.json()["entries"]


def test_an_answered_row_carries_the_figures_the_colour_is_read_off(world, ctype):
    _, patient = corporate_patient(world)
    answered_entries(world, ctype, patient, ["16"], ApprovalStatus.APPROVED, amount=200_000)

    row = chart_rows(world, patient)[0]
    money = row["money"]
    assert money is not None
    total, company, patient_share = (
        piasters(money["total"]),
        piasters(money["company"]),
        piasters(money["patient"]),
    )
    # The company approved 2,000.00 on a 2,500.00 procedure: the patient carries the difference.
    assert (total, company, patient_share) == (250_000, 200_000, 50_000)
    # A split that does not add up would still be "not null", so the sum is asserted too.
    assert company + patient_share == total
    assert patient_share == total - company

    entry = row["id"]
    from apps.chart.models import ToothEntry

    stored = entry_money(ToothEntry.objects.get(pk=entry))
    assert (total, company, patient_share) == stored
    # And the pill beside them says the same thing: the company does not cover all of it.
    assert row["claim_band"] == claim_band(ToothEntry.objects.get(pk=entry)) == "share"


def test_a_procedure_nobody_priced_shows_no_figure_at_all(world, ctype):
    _, patient = corporate_patient(world)
    unpriced = ProcedureType.objects.create(
        code="unpriced_probe", name_ar="إجراء بلا سعر", color="#111111", sort=99
    )
    record_entry(
        user=world["doctor"],
        patient=patient,
        dentition="permanent",
        tooth="36",
        procedure_type_id=unpriced.pk,
        status="planned",
    )
    row = chart_rows(world, patient)[0]
    # Null, never zero: a row priced at zero and a row never priced are different things.
    assert row["money"] is None


def cash_patient(world, name="نقدي بلا شركة"):
    from apps.chart.tests.test_chart_queries import _phones
    from apps.patients.models import Patient
    from apps.patients.tests.helpers import payload

    body = payload(full_name=name, phone_raw=next(_phones), payer_type="cash")
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return Patient.objects.get(pk=r.json()["id"])


def cash_entries(world, ctype, patient, teeth):
    for tooth in teeth:
        record_entry(
            user=world["doctor"],
            patient=patient,
            dentition="permanent",
            tooth=tooth,
            procedure_type_id=ctype.pk,
            status="planned",
        )


def test_a_cash_row_shows_its_price_and_no_company_share(world, ctype):
    """A cash patient has a price and pays it; only the company's share is genuinely nothing."""
    patient = cash_patient(world)
    cash_entries(world, ctype, patient, ["16"])
    row = chart_rows(world, patient)[0]
    money = row["money"]
    assert money is not None
    assert money["company"] is None
    assert piasters(money["total"]) > 0
    assert piasters(money["patient"]) == piasters(money["total"])
    assert row["claim_band"] is None


def test_a_cash_chart_does_not_price_its_rows(world, ctype):
    """The reviewer's count: the columns must not add a lookup to every cash chart load."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    patient = cash_patient(world)
    cash_entries(world, ctype, patient, ["16"])
    with CaptureQueriesContext(connection) as one:
        assert (
            world["c"]["reception"].get(f"/api/v1/patients/{patient.pk}/chart/").status_code == 200
        )
    cash_entries(world, ctype, patient, ["17", "18", "26", "27", "28"])
    with CaptureQueriesContext(connection) as six:
        assert (
            world["c"]["reception"].get(f"/api/v1/patients/{patient.pk}/chart/").status_code == 200
        )
    assert len(six) == len(one), f"1 cash entry {len(one)} queries, 6 entries {len(six)}"
