"""Discarding a draft (MONEY-RULES 8): no shift is not a closed shift."""

from __future__ import annotations

import pytest
from django.utils import timezone

from apps.billing.models import Invoice, Shift
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.billing.tests.helpers import code_of, draft, open_shift
from apps.patients.models import Patient

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(billing_world):  # noqa: F811
    return billing_world


def test_a_draft_with_no_drawer_is_discarded_not_refused(world):
    """A draft that never had a drawer has no closed shift behind it, so it can always go.

    It used to answer 409 shift_closed, "الفاتورة دي شيفتها مقفول", about a bill whose shift was
    never set: the desk was told something false about their money."""
    assert not Shift.objects.filter(branch_id=world["branch"].pk, closed_at__isnull=True).exists()
    # Through the ORM, because the API will not open a draft without a drawer and the state we
    # are testing is the one the completion makes: a bill with no shift on it.
    patient = Patient.objects.get(pk=world["patient"])
    inv = Invoice.objects.create(
        patient=patient,
        payer_type=patient.payer_type,
        company_id=patient.company_id,
        medical_card_number=patient.medical_card_number,
        branch_id=patient.branch_id,
        doctor_id=world["doctor"].pk,
        shift=None,
        invoice_date=timezone.localdate(),
        created_by=world["users"]["reception"],
        updated_by=world["users"]["reception"],
    )
    assert inv.shift_id is None
    d = world["c"]["reception"].delete(f"/api/v1/invoices/{inv.pk}/")
    assert d.status_code == 204
    assert Invoice.all_objects.get(pk=inv.pk).is_deleted


def test_a_draft_on_a_closed_drawer_still_refuses(world):
    """The guard is real, and it still bites when the draft really does sit on a closed drawer."""
    s = open_shift(world, "reception")
    r = draft(world)
    assert r.status_code == 201, r.json()
    inv = Invoice.objects.get(pk=r.json()["id"])
    inv.shift_id = s["id"]
    inv.save(update_fields=["shift"])
    Shift.objects.filter(pk=s["id"]).update(closed_at=timezone.now())
    d = world["c"]["reception"].delete(f"/api/v1/invoices/{inv.pk}/")
    assert d.status_code == 409
    assert code_of(d) == "shift_closed"
    assert not Invoice.all_objects.get(pk=inv.pk).is_deleted
