"""MONEY-RULES 38: a cashier's money is its own shift's, unless the branch says otherwise.

The desk keeps working: an invoice that still owes something is collectable whatever shift issued
it, and the cash lands in the drawer that took it. What narrows is the list - a cashier does not
browse the branch's takings.
"""

from __future__ import annotations

import pytest

from apps.billing.models import Payment
from apps.billing.tests.helpers import issued, line, open_shift, pay
from apps.core.models import Role, RolePermission

# What the owner or branch manager writes when closing a drawer that still owes (MONEY-RULES 17).
OWING_CLOSE_REASON = "الفاتورة لسه عليها باقي، والمدير قافل الدرج"


def pt(egp_text: str) -> int:
    whole, _, frac = egp_text.partition(".")
    return int(whole) * 100 + int(frac or 0)


def close(
    world,
    shift,
    counted: str = "0.00",
    who: str = "reception",
    override_reason: str = "",
):
    """Close a drawer. A drawer that still owes closes only on the owner's or the branch manager's
    written reason (MONEY-RULES 17), so the tests that close an owing drawer pass `who="manager"`
    and a reason - the cashier's own word does not close it."""
    body = {"counted_cash": counted, "note": ""}
    if override_reason:
        body["override_reason"] = override_reason
    r = world["c"][who].post(f"/api/v1/shifts/{shift['id']}/close/", body, format="json")
    assert r.status_code == 200, r.json()
    return r.json()


def listed(world, who: str = "reception") -> set[int]:
    r = world["c"][who].get("/api/v1/invoices/", {"branch": world["branch"].pk})
    assert r.status_code == 200, r.json()
    return {row["id"] for row in r.json()}


@pytest.fixture
def desk(world):
    """Two drawers side by side: reception's own and reception2's, both open.

    Three invoices: one of reception's own (paid in full, in their own drawer), one of reception2's
    that still owes, and one of reception2's that is paid in full - the row a cashier must not be
    reading. reception keeps a drawer open on purpose: with no open shift a cashier's money list
    answers nothing at all, because the list is pinned to the counter they are sitting at
    (MONEY-RULES 38), and then this fixture would be testing the empty answer instead of the
    narrowing it is named for.
    """
    open_shift(world)
    mine = issued(world)
    pay(world, mine["id"], pt(mine["total"]))

    open_shift(world, who="reception2")
    owing = issued(world, who="reception2")
    settled = issued(world, who="reception2", lines=[line(world, "CROWN")])
    pay(world, settled["id"], pt(settled["total"]), who="reception2")
    return {"mine": mine, "owing": owing, "settled": settled}


# --- what a cashier reads ------------------------------------------------------------------------
def test_38_reception_reads_its_own_shift_and_every_invoice_that_still_owes(world, desk):
    rows = listed(world)
    assert desk["mine"]["id"] in rows  # my drawer's invoice, even though it is paid
    assert desk["owing"]["id"] in rows  # another shift's, but it still owes: collectable
    assert desk["settled"]["id"] not in rows  # another shift's, paid in full: not my money


def test_38_the_manager_and_the_owner_read_the_whole_branch(world, desk):
    for who in ("manager", "owner"):
        rows = listed(world, who)
        assert {desk["mine"]["id"], desk["owing"]["id"], desk["settled"]["id"]} <= rows, who


def test_38_the_branch_can_take_the_capability_away(world, desk):
    role = Role.objects.get(code="reception")
    RolePermission.objects.filter(role=role, codename="money.own_shift").delete()
    rows = listed(world)
    assert {desk["mine"]["id"], desk["owing"]["id"], desk["settled"]["id"]} <= rows


def test_38_a_patient_file_is_whole_whatever_the_shift(world, desk):
    """The list narrows; the patient's own file does not, because its balance is the whole debt."""
    r = world["c"]["reception"].get(
        "/api/v1/invoices/", {"patient": world["patient"], "limit": 200}
    )
    assert r.status_code == 200, r.json()
    rows = {row["id"] for row in r.json()}
    assert {desk["mine"]["id"], desk["owing"]["id"], desk["settled"]["id"]} <= rows


def test_38_a_patient_file_is_whole_even_with_no_drawer_open(world):
    """Between shifts the desk still reads the patient's file, not an empty screen.

    The money list is pinned to the counter the cashier sits at, and with no open shift it answers
    nothing at all (MONEY-RULES 38) - that is the list, and it stays that way. The patient's own
    file is not that list: its balance is the patient's whole debt, so a file that answered no
    invoices beside a balance counting all of them is a screen nobody can use at the desk.
    """
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], pt(inv["total"]))
    close(world, s, counted=inv["total"])  # paid in full: the cashier closes their own drawer

    assert (
        world["c"]["reception"].get("/api/v1/invoices/", {"branch": world["branch"].pk}).json()
        == []
    )
    r = world["c"]["reception"].get(
        "/api/v1/invoices/", {"patient": world["patient"], "limit": 200}
    )
    assert r.status_code == 200, r.json()
    assert inv["id"] in {row["id"] for row in r.json()}


def test_38_the_balance_is_the_patients_whole_debt_for_everyone_who_may_see_it(world, desk):
    as_reception = world["c"]["reception"].get(f"/api/v1/patients/{world['patient']}/balance/")
    as_manager = world["c"]["manager"].get(f"/api/v1/patients/{world['patient']}/balance/")
    assert as_reception.status_code == 200 and as_manager.status_code == 200
    assert as_reception.json()["balance"] == as_manager.json()["balance"]


# --- the drawer ----------------------------------------------------------------------------------
def test_38_an_old_invoice_collected_today_lands_in_todays_drawer(world):
    """The case that matters at the desk: yesterday's debt, today's cash."""
    first = open_shift(world)
    old = issued(world)  # 850.00, issued and left unpaid in the first shift
    # The drawer still owes, so it closes on the manager's written reason (MONEY-RULES 17). That is
    # the known case: the bill belongs to this drawer, and the override is the way out of it.
    close(world, first, counted="0.00", who="manager", override_reason=OWING_CLOSE_REASON)

    second = open_shift(world)  # a new drawer, float 0
    assert pay(world, old["id"], pt(old["total"])).status_code == 201

    payment = Payment.objects.get(invoice_id=old["id"])
    assert payment.shift_id == second["id"]
    assert payment.late_collection is True

    review = world["c"]["reception"].get(f"/api/v1/shifts/{second['id']}/").json()
    assert review["cash_collected"] == old["total"]
    assert review["expected_cash"] == old["total"]
    assert review["late_collections"]["count"] == 1
    assert review["late_collections"]["total"] == old["total"]
    # And the invoice stays in the cashier's list: their hand is on it.
    assert old["id"] in listed(world)


def test_38_the_drawer_list_is_my_own_shifts(world, desk):
    rows = world["c"]["reception"].get("/api/v1/shifts/").json()["results"]
    assert [row["cashier"]["full_name"] for row in rows] == [world["users"]["reception"].full_name]
    mine = world["c"]["manager"].get("/api/v1/shifts/").json()["results"]
    assert len(mine) == 2  # the manager keeps the branch


def test_38_the_home_money_block_counts_my_own_shift(world):
    first = open_shift(world)
    mine = issued(world)
    pay(world, mine["id"], 20_000)
    # 200.00 of 850.00 collected: the drawer still owes, so the manager closes it on the record.
    close(world, first, counted="200.00", who="manager", override_reason=OWING_CLOSE_REASON)

    open_shift(world, who="reception2")
    theirs = issued(world, who="reception2")
    pay(world, theirs["id"], 50_000, who="reception2")

    as_reception = world["c"]["reception"].get("/api/v1/home/").json()["money"]
    as_manager = world["c"]["manager"].get("/api/v1/home/").json()["money"]
    assert as_reception["collected"] == "200.00"
    assert as_manager["collected"] == "700.00"


# --- what stays open -----------------------------------------------------------------------------
def test_38_a_receipt_for_another_shifts_payment_still_prints(world, desk):
    """A receipt is the patient's copy. Printing it is not browsing the branch's money."""
    payment = Payment.objects.filter(invoice_id=desk["settled"]["id"]).first()
    r = world["c"]["reception"].get(
        f"/api/v1/invoices/{desk['settled']['id']}/receipt/", {"payment": payment.pk}
    )
    assert r.status_code == 200, r.json()


def test_38_company_money_is_not_drawer_money(world, desk):
    """Approvals are the branch's, not a shift's: reception still reads them."""
    r = world["c"]["reception"].get("/api/v1/approvals/")
    assert r.status_code == 200, r.json()


# --- the capability itself -----------------------------------------------------------------------
def test_38_reception_holds_it_and_the_branch_roles_do_not(seeded):
    # The company reviewer was given reception's set whole (Youssef, 7 Dec) except this one flag,
    # and withholding it is deliberate: with it his refund queue would narrow to shifts he never
    # opened and come back empty; without it his money lists are the branch's, which is what makes
    # him answerable for every shift's refunds. If this test goes red, do not "fix" it by adding
    # the flag - read the note in apps/core/permissions_registry.py.
    held = {
        code: Role.objects.get(code=code).permissions.filter(codename="money.own_shift").exists()
        for code in ("reception", "branch_manager", "accountant", "insurance_auditor")
    }
    assert held == {
        "reception": True,
        "branch_manager": False,
        "accountant": False,
        "insurance_auditor": False,
    }


def test_38_me_says_whether_the_money_screens_are_narrowed(world):
    assert world["c"]["reception"].get("/api/v1/auth/me/").json()["money_own_shift"] is True
    assert world["c"]["manager"].get("/api/v1/auth/me/").json()["money_own_shift"] is False
    # The owner holds every permission, and is never narrowed anyway.
    assert world["c"]["owner"].get("/api/v1/auth/me/").json()["money_own_shift"] is False
