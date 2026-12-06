"""The invoice list says which counter a bill belongs to, filters by it and by unpaid, and a
cashier sees their own counter whatever the screen asks for (Youssef, 6 Dec)."""

from __future__ import annotations

import pytest

from apps.appointments.models import Counter
from apps.billing.models import Shift
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.billing.tests.helpers import egp, issued, open_shift

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(billing_world):  # noqa: F811
    return billing_world


def _shift(world, who, counter=None):
    body = {"branch": world["branch"].pk, "opening_float": egp(0)}
    if counter is not None:
        body["counter"] = counter.pk
    r = world["c"][who].post("/api/v1/shifts/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def test_a_bill_carries_its_counter(world):
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    _shift(world, "reception", one)
    inv = issued(world)
    row = world["c"]["reception"].get("/api/v1/invoices/").json()[0]
    assert row["id"] == inv["id"]
    assert row["counter"] == {"id": one.pk, "name": "كاونتر 1"}


def test_a_bill_with_no_counter_answers_null(world):
    open_shift(world)
    issued(world)
    assert world["c"]["reception"].get("/api/v1/invoices/").json()[0]["counter"] is None


def test_the_unpaid_filter_lists_only_what_still_owes(world):
    open_shift(world)
    owed = issued(world)
    paid = issued(world)
    r = world["c"]["reception"].post(
        f"/api/v1/invoices/{paid['id']}/payments/",
        {"method": "cash", "amount": paid["total"]},
        format="json",
    )
    assert r.status_code == 201, r.json()
    rows = world["c"]["reception"].get("/api/v1/invoices/?unpaid=1").json()
    assert [row["id"] for row in rows] == [owed["id"]]
    assert rows[0]["remaining"] != "0.00"


def test_the_counter_filter_narrows_the_list(world):
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    two = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 2")
    _shift(world, "reception", one)
    first = issued(world)
    Shift.objects.filter(user=world["users"]["reception"]).update(closed_at="2026-12-06T20:00:00Z")
    _shift(world, "reception2", two)
    second = issued(world, who="reception2")
    manager = world["c"]["manager"]
    assert [r["id"] for r in manager.get(f"/api/v1/invoices/?counter={one.pk}").json()] == [
        first["id"]
    ]
    assert [r["id"] for r in manager.get(f"/api/v1/invoices/?counter={two.pk}").json()] == [
        second["id"]
    ]


def test_a_cashier_sees_their_own_counter_whatever_they_ask_for(world):
    """MONEY-RULES 38: the drawer answers for the counter the person is sitting at."""
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    two = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 2")
    _shift(world, "reception2", two)
    theirs = issued(world, who="reception2")
    Shift.objects.filter(user=world["users"]["reception2"]).update(closed_at="2026-12-06T20:00:00Z")
    _shift(world, "reception", one)
    mine = issued(world)
    rows = world["c"]["reception"].get(f"/api/v1/invoices/?counter={two.pk}").json()
    assert [r["id"] for r in rows] == [mine["id"]]
    assert theirs["id"] not in [r["id"] for r in rows]
    # And with no open shift at all, a cashier's list is empty rather than the branch's.
    Shift.objects.filter(user=world["users"]["reception"]).update(closed_at="2026-12-06T21:00:00Z")
    assert world["c"]["reception"].get("/api/v1/invoices/").json() == []


def test_the_counter_picker_names_who_is_sitting_there(world):
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    Counter.objects.create(branch=world["branch"], name_ar="كاونتر 2")
    _shift(world, "reception", one)
    rows = world["c"]["reception"].get(f"/api/v1/counters/?branch={world['branch'].pk}").json()
    by_name = {row["name"]: row for row in rows}
    assert by_name["كاونتر 1"]["open_shift"]["user"]["id"] == world["users"]["reception"].pk
    assert by_name["كاونتر 2"]["open_shift"] is None
