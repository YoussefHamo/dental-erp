"""One lock order everywhere: shifts by id, then the invoice (MONEY-RULES 11, ARCHITECTURE s10).

issue/void used to take the invoice first while payments took the shifts first; the two orders
deadlocked about 1 round in 15. These tests run the orders against each other and fail on any
crash (a deadlock surfaces as OperationalError)."""

from __future__ import annotations

import pytest

from apps.billing.services import invoices, payments
from apps.billing.tests.helpers import draft, issued, open_shift
from apps.billing.tests.test_concurrency import pay_job, run_parallel

pytestmark = pytest.mark.django_db(transaction=True)
ROUNDS = 40


def test_issue_against_payment_never_deadlocks(world):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    u1, u2 = world["users"]["reception"], world["users"]["reception2"]
    for _ in range(ROUNDS):
        inv = draft(world).json()
        run_parallel(
            [
                lambda i=inv["id"]: invoices.issue(user=u1, invoice_id=i),
                pay_job(u2, inv["id"], 10_000),
            ]
        )


def test_void_against_payment_never_deadlocks(world):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    u1, u2 = world["users"]["reception"], world["users"]["reception2"]
    for _ in range(ROUNDS):
        inv = issued(world)
        run_parallel(
            [
                lambda i=inv["id"]: invoices.void(user=u1, invoice_id=i, reason="test reason"),
                pay_job(u2, inv["id"], 10_000),
            ]
        )


def test_void_against_refund_never_deadlocks(world):
    open_shift(world, "reception")
    open_shift(world, "accountant")
    u1, acc = world["users"]["reception"], world["users"]["accountant"]
    for _ in range(ROUNDS):
        inv = issued(world)
        p = payments.take_payment(user=u1, invoice_id=inv["id"], method="cash", amount_pt=10_000)
        run_parallel(
            [
                lambda i=inv["id"]: invoices.void(user=u1, invoice_id=i, reason="test reason"),
                lambda pk=p.pk: payments.refund(
                    user=acc, payment_id=pk, amount_pt=10_000, reason="test"
                ),
            ]
        )
