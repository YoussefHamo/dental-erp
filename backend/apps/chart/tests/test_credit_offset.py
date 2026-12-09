"""A patient's credit comes off the next invoice, and what is left can be asked back
(MONEY-RULES 37, Youssef 9 Dec: the credit is deducted when an invoice is issued, and a refund can
be requested at any time)."""

from __future__ import annotations

import pytest

from apps.billing.models import (
    AdvanceUse,
    CreditUse,
    InvoiceStatus,
    PatientCredit,
    Payment,
    PaymentKind,
)
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.common import paid_toward
from apps.billing.tests.helpers import (
    approve_refund,
    code_of,
    open_shift,
    pay,
    pay_refund,
    refund_request,
)
from apps.chart.tests.test_undo_money import (
    approve,
    complete,
    deposit,
)
from apps.patients.tests.helpers import payload  # noqa: E402

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 730 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="سلمى عادل", phone_raw=next(_phones))
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def invoiced(world, patient, entry):
    """The bill the entry is on, issued; the desk's drawer is opened once for the test."""
    from apps.billing.models import Shift

    if not Shift.objects.filter(closed_at__isnull=True, user=world["users"]["reception"]).exists():
        open_shift(world, "reception")
    entry.refresh_from_db()
    inv = entry.invoice_line.invoice
    if inv.status == InvoiceStatus.DRAFT:
        i = world["c"]["reception"].post(f"/api/v1/invoices/{inv.pk}/issue/")
        assert i.status_code == 200, i.json()
        inv.refresh_from_db()
    return inv


def two_credits(world, patient, priced_type):
    """Two paid 3000.00 bills, both undone: 6000.00 held for the patient, 3000.00 on each bill."""
    first = complete(world, patient, priced_type, tooth="16")
    a = invoiced(world, patient, first)
    assert pay(world, a.pk, 300_000).status_code == 201
    second = complete(world, patient, priced_type, tooth="17")
    b = invoiced(world, patient, second)
    assert pay(world, b.pk, 300_000).status_code == 201
    approve(world, first)
    approve(world, second, with_shift=False)
    assert PatientCredit.objects.count() == 2
    assert patient_balance_pt(world["users"]["owner"], patient) == -600_000
    return a, b


def next_bill(world, patient, priced_type, tooth="18"):
    entry = complete(world, patient, priced_type, tooth=tooth)
    return invoiced(world, patient, entry)


def test_37_the_next_invoice_takes_the_credit_oldest_first(world, patient, priced_type):
    a, b = two_credits(world, patient, priced_type)
    c = next_bill(world, patient, priced_type)
    assert c.status == InvoiceStatus.ISSUED
    uses = list(CreditUse.objects.filter(invoice=c))
    assert [(u.credit.invoice_id, u.amount_pt) for u in uses] == [(a.pk, 300_000)]
    assert paid_toward(c.pk) == 300_000
    # The oldest credit is spent, the other one is untouched, and no cash moved.
    assert patient_balance_pt(world["users"]["owner"], patient) == -300_000
    assert not Payment.objects.filter(invoice=c).exists()
    # The arithmetic is on the invoice: the line says how much and where from.
    detail = world["c"]["reception"].get(f"/api/v1/invoices/{c.pk}/").json()
    assert detail["credit_applied"] == "3000.00"
    assert detail["paid_state"] == "paid"
    assert detail["credit_uses"][0]["amount"] == "3000.00"
    assert detail["credit_uses"][0]["from_invoice"]["id"] == a.pk


def test_37_a_settled_bill_takes_no_more_payment(world, patient, priced_type):
    two_credits(world, patient, priced_type)
    c = next_bill(world, patient, priced_type)
    r = pay(world, c.pk, 100)
    assert r.status_code == 409
    assert code_of(r) == "invoice_settled"


def test_37_the_rest_of_the_credit_is_refunded_through_the_existing_ask(
    world, patient, priced_type
):
    a, b = two_credits(world, patient, priced_type)
    next_bill(world, patient, priced_type)
    # What is left is the credit on bill B, and it is asked back on the payment it came from.
    pb = Payment.objects.get(invoice=b, kind=PaymentKind.PAYMENT)
    asked = refund_request(world, pb.pk, 300_000, reason="المريض طلب فلوسه")
    assert asked.status_code == 201, asked.json()
    # Four eyes, as for any refund: the asker cannot answer it, and the desk pays only once
    # someone else approved.
    own = world["c"]["reception"].post(
        f"/api/v1/refund-requests/{asked.json()['id']}/decide/",
        {"decision": "approve"},
        format="json",
    )
    assert own.status_code == 403
    assert approve_refund(world, asked.json()["id"]).status_code == 200
    assert pay_refund(world, asked.json()["id"]).status_code == 200
    assert patient_balance_pt(world["users"]["owner"], patient) == 0
    # Paying it out does not ask for more: nothing else is owed back on that bill.
    assert RefundRequestCount.of(b) == 1


class RefundRequestCount:
    @staticmethod
    def of(invoice):
        from apps.billing.models import RefundRequest

        return RefundRequest.objects.filter(invoice=invoice).count()


def test_37_cash_a_later_bill_already_took_is_not_refundable_twice(world, patient, priced_type):
    a, b = two_credits(world, patient, priced_type)
    next_bill(world, patient, priced_type)
    pa = Payment.objects.get(invoice=a, kind=PaymentKind.PAYMENT)
    r = refund_request(world, pa.pk, 300_000, reason="المريض طلب فلوسه")
    assert r.status_code == 409
    assert code_of(r) == "refund_credit_spent"


def test_37_voiding_the_bill_gives_the_credit_back(world, patient, priced_type):
    a, b = two_credits(world, patient, priced_type)
    c = next_bill(world, patient, priced_type)
    r = world["c"]["manager"].post(
        f"/api/v1/invoices/{c.pk}/void/", {"reason": "فاتورة غلط"}, format="json"
    )
    assert r.status_code == 200, r.json()
    assert not CreditUse.objects.filter(is_deleted=False).exists()


def test_37_the_deposit_goes_first_then_the_credit(world, patient, priced_type):
    two_credits(world, patient, priced_type)
    deposit(world, patient, 100_000)
    c = next_bill(world, patient, priced_type)
    assert AdvanceUse.objects.get(invoice=c).amount_pt == 100_000
    assert sum(u.amount_pt for u in CreditUse.objects.filter(invoice=c)) == 200_000
    assert paid_toward(c.pk) == 300_000


def test_37_a_company_retraction_gives_the_credit_back_to_the_patient(world, patient, priced_type):
    a, b = two_credits(world, patient, priced_type)
    entry = complete(world, patient, priced_type, tooth="18")
    c = invoiced(world, patient, entry)
    assert paid_toward(c.pk) == 300_000
    charge = entry.invoice_line
    from apps.billing.services.completed import reverse_moved_charge

    reverse_moved_charge(charge, reason="تراجع", actor=world["users"]["owner"])
    c.refresh_from_db()
    assert c.total_pt == 0
    # The credit the bill took is the patient's again, not stranded on a bill of nothing.
    assert not CreditUse.objects.filter(invoice=c, is_deleted=False).exists()
    assert paid_toward(c.pk) == 0
    assert patient_balance_pt(world["users"]["owner"], patient) == -600_000
    # And it is refundable again on the payment it came from.
    pa = Payment.objects.get(invoice=a, kind=PaymentKind.PAYMENT)
    assert refund_request(world, pa.pk, 300_000, reason="المريض طلب فلوسه").status_code == 201


def test_37_a_company_retraction_gives_the_deposit_back_to_the_patient(world, patient, priced_type):
    open_shift(world, "reception")
    adv = deposit(world, patient, 300_000)
    entry = complete(world, patient, priced_type, tooth="18")
    c = invoiced(world, patient, entry)
    assert AdvanceUse.objects.get(invoice=c).amount_pt == 300_000
    from apps.billing.services.common import advance_remaining_pt
    from apps.billing.services.completed import reverse_moved_charge

    reverse_moved_charge(entry.invoice_line, reason="تراجع", actor=world["users"]["owner"])
    c.refresh_from_db()
    assert c.total_pt == 0
    assert not AdvanceUse.objects.filter(invoice=c, is_deleted=False).exists()
    assert advance_remaining_pt(adv) == 300_000
    assert patient_balance_pt(world["users"]["owner"], patient) == -300_000
