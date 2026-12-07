"""A stale demo drawer rolls its debt over instead of forcing the close (Youssef, 6 Dec).

Main, 6 Dec: "If seed_demo_day rolls a stale drawer over and that drawer has issued bills that
still owe, the seed must not force the close. Make it settle or void the small ones and, for
whatever genuinely remains, close through the manager override with a written reason."

The demo day's own drawers usually come out clean now that a completion issues a drawer-less bill,
so the branch that decides between "collect it" and "close on the manager's word" needs its own
test: the demo data does not always reach it.
"""

from __future__ import annotations

from apps.billing.models import Payment, Shift
from apps.billing.tests.helpers import issued, line, open_shift
from apps.core.management.commands.seed_demo_day import Command


def _drawer(world, shift_json) -> Shift:
    return Shift.objects.get(pk=shift_json["id"])


def test_the_rollover_collects_the_small_bill_and_leaves_the_big_one(world):
    s = open_shift(world)
    small = issued(world, "reception", [line(world, "EXAM")])  # 150.00
    big = issued(world, "reception", [line(world, "FILL")])  # 850.00

    left = Command()._roll_the_debt_forward(_drawer(world, s), world["users"]["reception"])

    assert left is True, (
        "a bill above the small-debt line stays owed, and the close needs an override"
    )
    assert Payment.objects.filter(invoice_id=small["id"]).exists(), "the small bill is collected"
    assert not Payment.objects.filter(invoice_id=big["id"]).exists(), "the big bill is not paid off"


def test_a_drawer_that_only_owes_small_bills_closes_without_an_override(world):
    s = open_shift(world)
    first = issued(world, "reception", [line(world, "EXAM")])
    second = issued(world, "reception", [line(world, "EXAM")])

    left = Command()._roll_the_debt_forward(_drawer(world, s), world["users"]["reception"])

    assert left is False, "nothing large is left, so the seed closes on the cashier's own word"
    paid = Payment.objects.filter(invoice_id__in=[first["id"], second["id"]]).count()
    assert paid == 2, "both small bills are collected, not left owing"


def test_the_rollover_leaves_a_settled_drawer_alone(world):
    s = open_shift(world)
    bill = issued(world, "reception", [line(world, "FILL")])
    world["c"]["reception"].post(
        f"/api/v1/invoices/{bill['id']}/payments/",
        {"method": "cash", "amount": bill["total"]},
        format="json",
    )

    left = Command()._roll_the_debt_forward(_drawer(world, s), world["users"]["reception"])

    assert left is False
    assert Payment.objects.filter(invoice_id=bill["id"]).count() == 1, "no second payment"
