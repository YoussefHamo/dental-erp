from datetime import date

import pytest

from apps.billing.models import Procedure, ProcedurePrice
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.chart.models import ProcedureType
from apps.core.tests.helpers import logged_in_client


@pytest.fixture
def world(billing_world):  # noqa: F811
    """The billing world (patient, doctor, clients) plus a signed-in doctor."""
    billing_world["c"]["doctor"] = logged_in_client(billing_world["doctor"])
    return billing_world


@pytest.fixture
def ctype(db):
    # Seed rows come from migration 0002; a transaction=True test flushes them away.
    procedure_type, _ = ProcedureType.objects.get_or_create(
        code="composite1",
        defaults={"name_ar": "كمبوزيت كلاس 1", "color": "#2563EB", "sort": 0},
    )
    return procedure_type


@pytest.fixture
def priced_type(world, ctype):
    """composite1 linked to FILL, priced at 3000.00, so it can be completed."""
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=300_000,
        effective_from=date(2026, 6, 1),
    )
    ProcedureType.objects.filter(pk=ctype.pk).update(billing_procedure=procedure)
    ctype.refresh_from_db()
    return ctype
