"""MONEY-RULES 18: a reviewer confirms a closed shift, and review never changes a number."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import Shift
from apps.billing.tests.helpers import code_of, issued, open_shift, pay
from apps.core.models import AuditLog, Branch

DAY = timezone.localdate(timezone.now(), CAIRO)


def close(world, shift, counted, who="reception"):
    r = world["c"][who].post(
        f"/api/v1/shifts/{shift['id']}/close/", {"counted_cash": counted}, format="json"
    )
    assert r.status_code == 200, r.json()
    return r.json()


def review(world, who, shift_id, note=None):
    body = {} if note is None else {"note": note}
    return world["c"][who].post(f"/api/v1/shifts/{shift_id}/review/", body, format="json")


def test_only_a_reviewer_reviews_and_a_difference_needs_a_reason(world):
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 85_000)  # 850.00 in the drawer
    assert review(world, "manager", s["id"]).status_code == 409  # still open
    closed = close(world, s, "800.00")
    assert closed["variance"] == "-50.00"
    # the cashier cannot review their own close
    assert review(world, "reception", s["id"], "نقص").status_code in (403, 404)
    # a difference needs a reason, and a blank one is no reason
    r = review(world, "manager", s["id"])
    assert r.status_code == 400 and code_of(r) == "review_note_required"
    assert review(world, "manager", s["id"], "   ").status_code == 400
    ok = review(world, "manager", s["id"], "نقص 50 جنيه في الدرج")
    assert ok.status_code == 200
    body = ok.json()
    assert body["review_state"] == "reviewed"
    assert body["reviewed_by"] and body["reviewed_at"]
    assert body["review_note"] == "نقص 50 جنيه في الدرج"
    # review changes no number
    assert (body["counted_cash"], body["expected_cash"], body["variance"]) == (
        "800.00",
        "850.00",
        "-50.00",
    )
    # and it happens once
    again = review(world, "manager", s["id"], "تاني")
    assert again.status_code == 409 and code_of(again) == "shift_already_reviewed"


def test_a_matching_close_needs_no_note_and_the_audit_row_names_the_reviewer(world):
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 85_000)
    close(world, s, "850.00")
    r = review(world, "accountant", s["id"])
    assert r.status_code == 200 and r.json()["review_note"] == ""
    row = AuditLog.objects.filter(object_type="shift", object_id=str(s["id"])).latest("id")
    assert row.actor_id == world["users"]["accountant"].pk
    assert row.before == {"reviewed": False}
    assert row.after == {"reviewed": True, "review_note": "", "variance_pt": 0}


def test_a_manager_reviews_only_their_own_branch(world):
    other = Branch.objects.create(center=world["branch"].center, code="AL", name_ar="فرع تاني")
    now = timezone.now()
    shift = Shift.objects.create(
        branch=other,
        user=world["users"]["reception2"],
        opened_at=now,
        opening_float_pt=0,
        expected_cash_pt=0,
        counted_cash_pt=0,
        variance_pt=0,
        totals={},
        closed_at=now,
        closed_by=world["users"]["reception2"],
    )
    assert review(world, "manager", shift.pk).status_code == 404
    assert review(world, "owner", shift.pk).status_code == 200


def test_the_list_shows_the_branch_newest_first_with_the_unreviewed_count(world):
    s1 = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 85_000)
    close(world, s1, "850.00")
    s2 = open_shift(world, "reception2")
    close(world, s2, "0.00", who="reception2")

    r = world["c"]["manager"].get(f"/api/v1/shifts/?branch={world['branch'].pk}&state=pending")
    body = r.json()
    assert r.status_code == 200
    assert body["unreviewed"] == 2
    assert [x["id"] for x in body["results"]] == [s2["id"], s1["id"]]
    assert all(x["review_state"] == "pending" for x in body["results"])
    assert body["results"][0]["business_date"] == DAY.isoformat()
    assert body["results"][0]["closed_by"]["full_name"]

    # the cashier only ever lists their own
    own = world["c"]["reception"].get("/api/v1/shifts/").json()
    assert [x["id"] for x in own["results"]] == [s1["id"]]

    # a reviewed shift leaves the pending list and the count
    review(world, "manager", s1["id"])
    after = world["c"]["manager"].get("/api/v1/shifts/?state=pending").json()
    assert after["unreviewed"] == 1
    reviewed = world["c"]["manager"].get("/api/v1/shifts/?state=reviewed").json()
    assert [x["id"] for x in reviewed["results"]] == [s1["id"]]

    # the date range is the Cairo business day
    yesterday = (DAY - timedelta(days=1)).isoformat()
    old = world["c"]["manager"].get(f"/api/v1/shifts/?date_to={yesterday}").json()
    assert old["results"] == [] and old["unreviewed_in_range"] == 0
    assert old["unreviewed"] == 1  # the badge counts the whole branch, whatever the window


def test_a_pending_shift_older_than_the_window_still_counts_in_the_badge(world):
    long_ago = timezone.now() - timedelta(days=20)
    old = Shift.objects.create(
        branch=world["branch"],
        user=world["users"]["reception2"],
        opened_at=long_ago,
        opening_float_pt=0,
        expected_cash_pt=1_000,
        counted_cash_pt=1_000,
        variance_pt=0,
        totals={},
        closed_at=long_ago,
        closed_by=world["users"]["reception2"],
    )
    since = (DAY - timedelta(days=6)).isoformat()
    body = (
        world["c"]["manager"]
        .get(f"/api/v1/shifts/?branch={world['branch'].pk}&date_from={since}")
        .json()
    )
    assert body["results"] == []
    assert body["unreviewed_in_range"] == 0
    assert body["unreviewed"] == 1
    wide = (
        world["c"]["manager"]
        .get(f"/api/v1/shifts/?branch={world['branch'].pk}&state=pending")
        .json()
    )
    assert [x["id"] for x in wide["results"]] == [old.pk]
    # newest business day first, whatever the row ids say
    recent = open_shift(world)
    close(world, recent, "0.00")
    both = (
        world["c"]["manager"]
        .get(f"/api/v1/shifts/?branch={world['branch'].pk}&state=pending")
        .json()
    )
    assert [x["id"] for x in both["results"]] == [recent["id"], old.pk]
    assert (
        world["c"]["manager"]
        .post(f"/api/v1/shifts/{recent['id']}/review/", {"note": "x"}, format="json")
        .status_code
        == 200
    )
    assert review(world, "manager", old.pk).status_code == 200
    again = world["c"]["manager"].get(f"/api/v1/shifts/?branch={world['branch'].pk}").json()
    assert again["unreviewed"] == 0


def test_the_invoices_paid_in_a_shift_are_reachable(world):
    s = open_shift(world)
    inv = issued(world)
    pay(world, inv["id"], 1000)
    r = world["c"]["manager"].get(f"/api/v1/invoices/?shift={s['id']}")
    assert r.status_code == 200
    assert [x["id"] for x in r.json()] == [inv["id"]]
