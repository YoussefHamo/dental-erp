"""The invoice list says which counter a bill belongs to, filters by it and by unpaid, and a
cashier sees their own counter whatever the screen asks for (Youssef, 6 Dec)."""

from __future__ import annotations

import pytest

from django.utils import timezone

from apps.appointments.models import Counter
from apps.billing.models import Invoice, Shift
from apps.core.models import Branch
from apps.core.tests.helpers import logged_in_client
from apps.patients.models import Patient
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.billing.tests.helpers import draft, egp, issued, open_shift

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
    assert world["c"]["manager"].get("/api/v1/invoices/").json()[0]["counter"] is None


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
    rows = world["c"]["manager"].get("/api/v1/invoices/?unpaid=1").json()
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


def test_the_unpaid_filter_never_shows_a_draft_or_a_void_bill(world):
    """The filter is money still to collect: a draft is not a bill yet, a void one never will be."""
    open_shift(world)
    owed = issued(world)
    hand_made = draft(world).json()
    voided = issued(world)
    r = world["c"]["manager"].post(
        f"/api/v1/invoices/{voided['id']}/void/", {"reason": "خطأ في التسعير"}, format="json"
    )
    assert r.status_code == 200, r.json()
    rows = world["c"]["manager"].get("/api/v1/invoices/?unpaid=1").json()
    ids = [row["id"] for row in rows]
    assert ids == [owed["id"]]
    assert hand_made["id"] not in ids and voided["id"] not in ids


def test_a_cashier_whose_open_shift_has_no_counter_gets_no_rows(world):
    """Not the branch's owing bills: those sit in other drawers (MONEY-RULES 38)."""
    Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    Shift.objects.create(
        branch=world["branch"], user=world["users"]["reception"], opened_at="2026-12-06T09:00:00Z"
    )
    issued(world)
    rows = world["c"]["reception"].get(
        f"/api/v1/invoices/?branch={world['branch'].pk}&unpaid=1&counter=1"
    )
    assert rows.status_code == 200 and rows.json() == []


def test_opening_a_shift_in_a_branch_with_counters_needs_the_counter(world):
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    r = world["c"]["reception"].post(
        "/api/v1/shifts/", {"branch": world["branch"].pk, "opening_float": "0.00"}, format="json"
    )
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "counter_required"
    ok = world["c"]["reception"].post(
        "/api/v1/shifts/",
        {"branch": world["branch"].pk, "opening_float": "0.00", "counter": one.pk},
        format="json",
    )
    assert ok.status_code == 201, ok.json()


def test_a_branch_with_no_counters_opens_a_shift_as_before(world):
    r = world["c"]["reception"].post(
        "/api/v1/shifts/", {"branch": world["branch"].pk, "opening_float": "0.00"}, format="json"
    )
    assert r.status_code == 201, r.json()


def _open_shift_of(world, who="reception"):
    return (
        Shift.objects.filter(user=world["users"][who], closed_at__isnull=True)
        .order_by("-pk")
        .first()
    )


def test_the_empty_list_and_needs_counter_are_the_same_state(world):
    """One drawer, two answers: the list is empty because the flag is true, and both turn over
    together when the branch keeps no counters (reviewer, 6 Dec)."""
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    _shift(world, "reception", one)
    issued(world)
    shift = _open_shift_of(world)
    shift.counter = None  # a drawer opened before the counter rule existed
    shift.save(update_fields=["counter"])
    assert world["c"]["reception"].get("/api/v1/invoices/").json() == []
    body = world["c"]["reception"].get("/api/v1/shifts/").json()
    rows = body["results"] if isinstance(body, dict) else body
    assert [r["needs_counter"] for r in rows if r["is_open"]] == [True]
    # The branch stops keeping counters: the app soft-deletes them, so does this.
    Counter.objects.filter(branch=world["branch"]).update(is_deleted=True)
    assert world["c"]["reception"].get("/api/v1/invoices/").json() != []
    body = world["c"]["reception"].get("/api/v1/shifts/").json()
    rows = body["results"] if isinstance(body, dict) else body
    assert [r["needs_counter"] for r in rows if r["is_open"]] == [False]


def test_a_cashier_asking_for_another_branch_is_not_pinned_to_this_counter(world, make_user):
    """The pin is the drawer's own branch. A cashier who also works another branch asking for
    that branch's bills was answered with this counter, so it came back empty (reviewer, 6 Dec)."""
    one = Counter.objects.create(branch=world["branch"], name_ar="كاونتر 1")
    other = Branch.objects.create(
        center=world["branch"].center, code="XX", name_ar="فرع تاني", name_en="Other"
    )
    two = Counter.objects.create(branch=other, name_ar="كاونتر 1")
    desk = make_user("reception", ["MI", "XX"])
    mine = logged_in_client(desk)
    # The other branch's drawer first, so the one this person is standing behind now is MI's.
    elsewhere = Shift.objects.create(
        branch=other,
        user=desk,
        opened_at=timezone.now(),
        opening_float_pt=0,
        counter=two,
        created_by=desk,
    )
    r = mine.post(
        "/api/v1/shifts/",
        {"branch": world["branch"].pk, "opening_float": egp(0), "counter": one.pk},
        format="json",
    )
    assert r.status_code == 201, r.json()
    patient = Patient.objects.get(pk=world["patient"])
    bill = Invoice.objects.create(
        patient=patient,
        payer_type=patient.payer_type,
        company_id=patient.company_id,
        medical_card_number=patient.medical_card_number,
        branch=other,
        doctor_id=world["doctor"].pk,
        shift=elsewhere,
        invoice_date=patient.created_at.date(),
        created_by=desk,
    )
    assert mine.get("/api/v1/invoices/").json() == []  # this drawer holds nothing
    rows = mine.get(f"/api/v1/invoices/?branch={other.pk}").json()
    assert [row["id"] for row in rows] == [bill.pk]
