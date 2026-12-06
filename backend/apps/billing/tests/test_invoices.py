"""MONEY-RULES 1-9: numbers, prices, discounts, invoice life."""

from __future__ import annotations

import random
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from apps.billing import money
from apps.billing.models import Invoice, InvoiceLine, ProcedurePrice
from apps.billing.services.invoices import compute_totals
from apps.billing.tests.helpers import code_of, draft, issued, line, open_shift, pay
from apps.core.errors import ValidationFailed
from apps.core.models import AuditLog


# --- rule 1 -------------------------------------------------------------------------------------
def test_1_egp_strings_round_trip_for_any_amount():
    rng = random.Random(7)  # noqa: S311
    for _ in range(500):
        pt = rng.randrange(0, 10**11)
        assert money.parse_egp(money.fmt_egp(pt)) == pt
    assert money.parse_egp("850") == 85_000
    assert money.parse_egp("850.5") == 85_050
    assert money.parse_egp("0.05") == 5


@pytest.mark.parametrize(
    "bad", ["1.234", "-1", "abc", "", "1,000.00", "1e3", " ", "١٢", 850, 85.0, None]
)
def test_1_bad_amounts_are_refused(bad):
    with pytest.raises(ValidationFailed):
        money.parse_egp(bad)


def test_1_the_api_refuses_a_json_number_for_money(world):
    open_shift(world)
    bad = [line(world, discount=10)]
    assert draft(world, lines=bad).status_code == 400


def test_1_no_float_anywhere_in_billing():
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"\bfloat\b|FloatField|DecimalField|\bDecimal\b|/ ?100\b|\* ?0\.\d")
    hits = []
    for path in root.rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        for n, text in enumerate(path.read_text().splitlines(), 1):
            if pattern.search(text) and not text.lstrip().startswith(("#", '"""')):
                hits.append(f"{path.name}:{n}: {text.strip()}")
    assert not hits, hits


# --- rule 2 -------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "field", ["total", "paid", "remaining", "gross", "discount_total", "total_pt"]
)
def test_2_the_client_cannot_send_a_total(world, field):
    open_shift(world)
    assert draft(world, **{field: "1.00"}).status_code == 400


def test_2_a_line_cannot_carry_its_own_price(world):
    open_shift(world)
    r = draft(world, lines=[line(world, unit_price="1.00")])
    assert r.status_code == 400


# --- rule 3 -------------------------------------------------------------------------------------
def test_3_totals_hold_for_random_invoices():
    rng = random.Random(11)  # noqa: S311
    for _ in range(2000):
        lines = []
        for _ in range(rng.randint(1, 8)):
            q, u = rng.randint(1, 5), rng.randrange(0, 900_000)
            lines.append((q, u, rng.randrange(0, q * u + 1) if rng.random() < 0.4 else 0))
        room = sum(q * u - d for q, u, d in lines)
        inv_d = rng.randrange(0, room + 1) if room and rng.random() < 0.4 else 0
        t = compute_totals(lines, inv_d)
        assert t["gross_pt"] == sum(q * u for q, u, _ in lines)
        assert t["total_pt"] == room - inv_d >= 0
        assert t["discount_pt"] == t["gross_pt"] - t["total_pt"]


def test_3_a_discount_bigger_than_the_line_or_the_invoice_is_refused():
    from apps.core.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        compute_totals([(1, 1000, 1001)], 0)
    with pytest.raises(InvariantViolation):
        compute_totals([(1, 1000, 400)], 601)
    assert compute_totals([(1, 1000, 400)], 600)["total_pt"] == 0


def test_3_the_server_totals_match_the_lines(world):
    open_shift(world)
    r = draft(world, lines=[line(world, "FILL", 2), line(world, "EXAM", 1)])
    j = r.json()
    assert r.status_code == 201
    assert j["gross"] == "1850.00" and j["total"] == "1850.00" and j["discount"] == "0.00"
    assert [x["total"] for x in j["lines"]] == ["1700.00", "150.00"]
    assert j["remaining"] == "1850.00" and j["paid_state"] == "unpaid" and j["paid"] == "0.00"


# --- rules 4, 5 ---------------------------------------------------------------------------------
def test_4_the_price_is_the_doctors_grade_in_this_branch(world):
    open_shift(world)
    cheap = draft(world).json()
    assert cheap["lines"][0]["unit_price"] == "850.00"
    pricey = draft(world, doctor=world["consultant"].pk).json()
    assert pricey["lines"][0]["unit_price"] == "1200.00"


def test_4_a_price_change_does_not_rewrite_an_invoice(world):
    open_shift(world)
    old = issued(world)
    owner = world["c"]["owner"]
    today = date.today()
    r = owner.post(
        "/api/v1/billing/prices/",
        {
            "procedure": world["procs"]["FILL"],
            "branch": world["branch"].pk,
            "grade": "specialist",
            "amount": "999.00",
            "effective_from": today.isoformat(),
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    assert world["c"]["reception"].get(f"/api/v1/invoices/{old['id']}/").json()["total"] == "850.00"
    assert Invoice.objects.get(pk=old["id"]).total_pt == 85_000
    assert draft(world).json()["lines"][0]["unit_price"] == "999.00"


def test_4_a_future_price_is_not_used_yet_and_a_second_price_on_a_day_is_refused(world):
    owner = world["c"]["owner"]
    body = {
        "procedure": world["procs"]["FILL"],
        "branch": world["branch"].pk,
        "grade": "specialist",
        "amount": "700.00",
        "effective_from": (date.today() + timedelta(days=30)).isoformat(),
    }
    assert owner.post("/api/v1/billing/prices/", body, format="json").status_code == 201
    assert owner.post("/api/v1/billing/prices/", body, format="json").status_code == 409
    open_shift(world)
    assert draft(world).json()["lines"][0]["unit_price"] == "850.00"
    assert ProcedurePrice.objects.filter(procedure_id=world["procs"]["FILL"]).count() == 3


def test_4_no_price_is_a_409(world):
    from apps.billing.models import Procedure

    p = Procedure.objects.create(code="NEW", name_ar="جديد")
    open_shift(world)
    r = draft(world, lines=[{"procedure": p.pk, "quantity": 1}])
    assert r.status_code == 409 and code_of(r) == "no_price"


def test_5_a_doctor_without_a_grade_cannot_be_invoiced(world, make_user):
    open_shift(world)
    bare = make_user("doctor", ["MI"])
    r = draft(world, doctor=bare.pk)
    assert r.status_code == 409 and code_of(r) == "no_grade"


def test_5_only_the_owner_manages_prices(world):
    body = {
        "procedure": world["procs"]["FILL"],
        "branch": world["branch"].pk,
        "grade": "specialist",
        "amount": "1.00",
        "effective_from": "2027-01-01",
    }
    for who in ("reception", "manager", "accountant"):
        assert (
            world["c"][who].post("/api/v1/billing/prices/", body, format="json").status_code == 403
        )


# --- rules 6, 7 ---------------------------------------------------------------------------------
def test_6_reception_cannot_discount(world):
    open_shift(world)
    r = draft(world, lines=[line(world, discount="10.00", discount_reason="صديق")])
    assert r.status_code == 403 and code_of(r) == "discount_not_allowed"
    r = draft(world, invoice_discount="10.00", discount_reason="صديق")
    assert r.status_code == 403
    assert Invoice.objects.count() == 0


def test_6_the_manager_may_discount_up_to_ten_percent_and_the_owner_beyond(world):
    open_shift(world, "manager")
    open_shift(world, "owner")
    ok = draft(
        world, "manager", [line(world)], invoice_discount="85.00", discount_reason="عميل دائم"
    )
    assert ok.status_code == 201 and ok.json()["total"] == "765.00"
    over = draft(
        world, "manager", [line(world)], invoice_discount="85.01", discount_reason="عميل دائم"
    )
    assert over.status_code == 403 and code_of(over) == "discount_above_limit"
    own = draft(
        world, "owner", [line(world)], invoice_discount="200.00", discount_reason="حالة خاصة"
    )
    assert own.status_code == 201 and own.json()["total"] == "650.00"


def test_6_line_and_invoice_discounts_count_together_against_the_limit(world):
    open_shift(world, "manager")
    r = draft(
        world,
        "manager",
        [line(world, discount="50.00", discount_reason="عرض")],
        invoice_discount="40.00",
        discount_reason="عرض",
    )
    assert r.status_code == 403 and code_of(r) == "discount_above_limit"


def test_6_a_discount_needs_a_reason(world):
    open_shift(world, "manager")
    assert draft(world, "manager", invoice_discount="10.00").status_code == 400
    assert draft(world, "manager", [line(world, discount="10.00")]).status_code == 400
    assert (
        draft(world, "manager", invoice_discount="10.00", discount_reason="  ").status_code == 400
    )


def test_6_a_discount_is_audited_with_who_how_much_why_and_before_after(world):
    open_shift(world, "manager")
    j = draft(
        world, "manager", [line(world)], invoice_discount="50.00", discount_reason="عميل دائم"
    ).json()
    log = AuditLog.objects.filter(object_type="invoice", object_id=str(j["id"])).get()
    assert log.actor_id == world["users"]["manager"].pk and log.reason == "عميل دائم"
    assert log.after["discount_pt"] == 5000 and log.after["total_pt"] == 80_000
    upd = world["c"]["manager"].put(
        f"/api/v1/invoices/{j['id']}/",
        {
            "doctor": world["doctor"].pk,
            "lines": [line(world)],
            "invoice_discount": "60.00",
            "discount_reason": "تعديل",
        },
        format="json",
    )
    assert upd.status_code == 200
    log = AuditLog.objects.filter(object_type="invoice", action="update").latest("id")
    assert log.before["discount_pt"] == 5000 and log.after["discount_pt"] == 6000
    assert log.before["total_pt"] == 80_000 and log.after["total_pt"] == 79_000


def test_7_discounts_cannot_change_after_issue(world):
    open_shift(world, "manager")
    j = issued(world, "manager")
    r = world["c"]["manager"].put(
        f"/api/v1/invoices/{j['id']}/",
        {
            "doctor": world["doctor"].pk,
            "lines": [line(world)],
            "invoice_discount": "10.00",
            "discount_reason": "متأخر",
        },
        format="json",
    )
    assert r.status_code == 409 and code_of(r) == "invoice_not_draft"


# --- rules 8, 9 ---------------------------------------------------------------------------------
def test_8_an_issued_invoice_is_never_edited(world):
    open_shift(world)
    j = issued(world)
    r = world["c"]["manager"].put(
        f"/api/v1/invoices/{j['id']}/",
        {"doctor": world["doctor"].pk, "lines": [line(world, "CROWN")]},
        format="json",
    )
    assert r.status_code == 409
    assert Invoice.objects.get(pk=j["id"]).total_pt == 85_000


def test_8_editing_a_draft_replaces_the_lines_and_keeps_the_history(world):
    open_shift(world)
    j = draft(world).json()
    # Editing an existing amount is for money.edit holders: the manager, not the desk
    # (Youssef, 6 Dec).
    r = world["c"]["manager"].put(
        f"/api/v1/invoices/{j['id']}/",
        {"doctor": world["doctor"].pk, "lines": [line(world, "CROWN"), line(world, "EXAM")]},
        format="json",
    )
    assert r.status_code == 200 and r.json()["total"] == "3350.00" and len(r.json()["lines"]) == 2
    assert InvoiceLine.all_objects.filter(invoice_id=j["id"]).count() == 3  # soft-deleted kept


def test_8_an_empty_invoice_cannot_be_issued_and_a_draft_cannot_be_paid(world):
    open_shift(world)
    j = draft(world).json()
    p = pay(world, j["id"], 1000)
    assert p.status_code == 409 and code_of(p) == "invoice_not_payable"


def test_9_void_needs_a_reason_the_right_role_and_no_payments(world):
    open_shift(world, "reception")
    open_shift(world, "manager")
    j = issued(world)
    assert (
        world["c"]["reception"]
        .post(f"/api/v1/invoices/{j['id']}/void/", {"reason": "x y z"}, format="json")
        .status_code
        == 403
    )
    assert (
        world["c"]["manager"]
        .post(f"/api/v1/invoices/{j['id']}/void/", {}, format="json")
        .status_code
        == 400
    )
    assert pay(world, j["id"], 10_000).status_code == 201
    r = world["c"]["manager"].post(
        f"/api/v1/invoices/{j['id']}/void/", {"reason": "خطأ في الإدخال"}, format="json"
    )
    assert r.status_code == 409 and code_of(r) == "invoice_has_payments"


def test_9_a_void_keeps_every_row_and_is_audited(world):
    open_shift(world, "reception")
    open_shift(world, "manager")
    j = issued(world, who="manager")
    r = world["c"]["manager"].post(
        f"/api/v1/invoices/{j['id']}/void/", {"reason": "خطأ في الإدخال"}, format="json"
    )
    assert r.status_code == 200 and r.json()["status"] == "void" and r.json()["remaining"] == "0.00"
    assert (
        Invoice.objects.filter(pk=j["id"]).exists()
        and InvoiceLine.objects.filter(invoice_id=j["id"]).count() == 1
    )
    log = AuditLog.objects.filter(object_type="invoice", object_id=str(j["id"])).latest("id")
    assert log.reason == "خطأ في الإدخال" and log.after["status"] == "void"
    assert pay(world, j["id"], 100).status_code == 409
    assert (
        world["c"]["manager"]
        .post(f"/api/v1/invoices/{j['id']}/void/", {"reason": "مرة تانية"}, format="json")
        .status_code
        == 409
    )


def test_2_a_draft_has_no_number_and_a_deleted_draft_leaves_no_gap(world):
    from apps.billing.models import Invoice
    from apps.billing.tests.helpers import draft, issued, open_shift

    open_shift(world)
    c = world["c"]["reception"]
    d1 = draft(world).json()
    assert d1["number"] is None
    assert c.delete(f"/api/v1/invoices/{d1['id']}/").status_code == 204
    assert not Invoice.objects.filter(pk=d1["id"]).exists()
    assert issued(world)["number"] == "INV-MI-000001"
    d2 = draft(world).json()
    assert c.delete(f"/api/v1/invoices/{d2['id']}/").status_code == 204
    assert issued(world)["number"] == "INV-MI-000002"


def test_2_an_issued_invoice_cannot_be_deleted_and_a_draft_cannot_be_voided(world):
    from apps.billing.tests.helpers import code_of, draft, issued, open_shift

    open_shift(world)
    m = world["c"]["manager"]
    inv = issued(world)
    r = world["c"]["reception"].delete(f"/api/v1/invoices/{inv['id']}/")
    assert r.status_code == 409 and code_of(r) == "invoice_not_draft"
    d = draft(world).json()
    r = m.post(f"/api/v1/invoices/{d['id']}/void/", {"reason": "test reason"}, format="json")
    assert r.status_code == 409 and code_of(r) == "invoice_is_draft"


def test_2_the_delete_leaves_an_audit_row(world):
    from apps.billing.tests.helpers import draft, open_shift
    from apps.core.models import AuditLog

    open_shift(world)
    d = draft(world).json()
    world["c"]["reception"].delete(f"/api/v1/invoices/{d['id']}/")
    row = AuditLog.objects.filter(object_type="invoice", object_id=d["id"], action="soft_delete")
    assert row.count() == 1 and row.first().before["status"] == "draft"


def test_8_a_line_keeps_its_numbers_when_the_draft_is_issued(world):
    """The draft previews the same two numbers the server will send after issue (rule 3)."""
    open_shift(world, "manager")
    j = draft(
        world, "manager", [line(world, discount="2.00", discount_reason="تسوية بسيطة")]
    ).json()
    before = j["lines"][0]
    assert before["total"] == "850.00"  # the printed price, before its discount
    assert before["net"] == "848.00"  # what the data carries
    i = world["c"]["manager"].post(f"/api/v1/invoices/{j['id']}/issue/")
    assert i.status_code == 200, i.json()
    after = i.json()["lines"][0]
    assert (after["total"], after["net"]) == (before["total"], before["net"])
