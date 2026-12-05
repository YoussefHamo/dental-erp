"""The price book: the center row, the branch fallback, and who reads or writes it.

MONEY-RULES 4 (a price is never edited; a branch with no price of its own charges the center row),
21 (who holds pricing.read and pricing.manage) and 23 (company lists fall back the same way).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.db import IntegrityError, transaction

from apps.billing.models import DoctorBilling, DoctorGrade, Procedure, ProcedurePrice
from apps.billing.services import pricing
from apps.billing.tests.helpers import egp, issued, open_shift
from apps.core.models import AuditLog, Branch
from apps.core.tests.helpers import logged_in_client
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 5)
OMIT = "__omit__"


def sm_branch() -> Branch:
    return Branch.objects.get(code="SM")


def add_price(client, procedure_id, grade, amount_pt, on=None, branch=OMIT):
    body = {
        "procedure": procedure_id,
        "grade": grade,
        "amount": egp(amount_pt),
        "effective_from": (on or TODAY).isoformat(),
    }
    if branch != OMIT:
        body["branch"] = branch
    return client.post("/api/v1/billing/prices/", body, format="json")


def price_list(client, branch_id, **params):
    return client.get("/api/v1/billing/prices/", {"branch": branch_id, **params})


def row_for(payload, code, grade):
    return next(r for r in payload["rows"] if r["code"] == code and r["grade"] == grade)


def test_a_branch_with_no_price_of_its_own_charges_the_center_row(world):
    owner = world["c"]["owner"]
    assert add_price(owner, world["procs"]["FILL"], "specialist", 99_000).status_code == 201
    sm = price_list(owner, sm_branch().pk).json()
    row = row_for(sm, "FILL", "specialist")
    assert row["amount"] == "990.00"
    assert row["source"] == "center"  # named as inherited, not passed off as this branch's own
    assert row["effective_from"] == TODAY.isoformat()
    # and the branch that has its own row still shows its own, never the center one
    mi = row_for(price_list(owner, world["branch"].pk).json(), "FILL", "specialist")
    assert mi["amount"] == "850.00" and mi["source"] == "branch"


def test_a_branch_price_beats_the_center_row_on_the_same_day(world):
    owner = world["c"]["owner"]
    assert add_price(owner, world["procs"]["FILL"], "specialist", 99_000).status_code == 201
    branch_row = add_price(
        owner, world["procs"]["FILL"], "specialist", 90_000, branch=world["branch"].pk
    )
    assert branch_row.status_code == 201, branch_row.json()
    mi = row_for(price_list(owner, world["branch"].pk).json(), "FILL", "specialist")
    assert mi["amount"] == "900.00" and mi["source"] == "branch"
    sm = row_for(price_list(owner, sm_branch().pk).json(), "FILL", "specialist")
    assert sm["amount"] == "990.00" and sm["source"] == "center"


def test_two_center_rows_for_one_day_are_refused(world):
    owner = world["c"]["owner"]
    assert add_price(owner, world["procs"]["FILL"], "specialist", 99_000).status_code == 201
    again = add_price(owner, world["procs"]["FILL"], "specialist", 98_000)
    assert again.status_code == 409, again.json()
    assert again.json()["error"]["code"] == "price_exists"
    assert ProcedurePrice.objects.filter(branch__isnull=True).count() == 1


def test_the_database_refuses_a_second_center_row_even_without_the_service(world):
    """The coalesced unique index is the guard, not the service: NULLs are distinct in Postgres."""
    proc = Procedure.objects.get(pk=world["procs"]["FILL"])
    grade = ProcedurePrice.objects.filter(procedure=proc).first().grade
    ProcedurePrice.objects.create(
        procedure=proc, branch=None, grade=grade, amount_pt=1, effective_from=TODAY
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        ProcedurePrice.objects.create(
            procedure=proc, branch=None, grade=grade, amount_pt=2, effective_from=TODAY
        )


def test_a_center_row_is_the_owners_alone(world):
    for who in ("manager", "reception", "accountant"):
        r = add_price(world["c"][who], world["procs"]["FILL"], "specialist", 99_000)
        assert r.status_code == 403, (who, r.json())
    assert ProcedurePrice.objects.filter(branch__isnull=True).count() == 0


def test_who_may_read_the_price_book(world, make_user):
    branch = world["branch"].pk
    for who in ("owner", "accountant", "reception"):
        assert price_list(world["c"][who], branch).status_code == 200, who
    assert price_list(logged_in_client(make_user("doctor", ["MI"])), branch).status_code == 200
    assert price_list(logged_in_client(make_user("warehouse", ["MI"])), branch).status_code == 403
    # a branch manager reads their own branch and nothing else
    assert price_list(world["c"]["manager"], branch).status_code == 200
    assert price_list(world["c"]["manager"], sm_branch().pk).status_code == 404


def test_the_book_lists_every_service_and_grade_and_names_an_empty_one(world):
    owner = world["c"]["owner"]
    bare = Procedure.objects.create(code="IMPL", name_ar="زرعة", category="زراعة")
    body = price_list(owner, world["branch"].pk).json()
    assert [g["code"] for g in body["grades"]] == ["specialist", "consultant"]
    row = row_for(body, "IMPL", "consultant")
    assert row["amount"] is None and row["source"] is None and row["effective_from"] is None
    assert body["branch"]["code"] == "MI"
    assert bare.pk == row["procedure"]


def test_the_book_filters_by_service_and_can_include_retired_ones(world):
    owner = world["c"]["owner"]
    Procedure.objects.filter(pk=world["procs"]["EXAM"]).update(is_active=False)
    active = price_list(owner, world["branch"].pk).json()["rows"]
    assert "EXAM" not in {r["code"] for r in active}
    every = price_list(owner, world["branch"].pk, include_inactive=True).json()["rows"]
    assert "EXAM" in {r["code"] for r in every}
    found = price_list(owner, world["branch"].pk, q="RCT").json()["rows"]
    assert {r["code"] for r in found} == {"RCT"}


def test_a_price_change_is_audited_with_the_previous_amount(world):
    owner = world["c"]["owner"]
    posted = add_price(
        owner, world["procs"]["FILL"], "specialist", 99_000, branch=world["branch"].pk
    )
    assert posted.status_code == 201, posted.json()
    entry = AuditLog.objects.filter(object_type="procedure_price").order_by("-id").first()
    assert entry.after["amount_pt"] == 99_000
    assert entry.before["amount_pt"] == 85_000  # what it replaced, so the log reads as a sentence
    assert entry.before["source"] == "branch"
    assert entry.after["branch"] == "MI"


def test_a_price_dated_in_the_past_leaves_an_issued_invoice_alone(world):
    """Past dates are safe only because the line carries its own unit price (MONEY-RULES 4)."""
    open_shift(world)
    old = issued(world)
    assert old["lines"][0]["unit_price"] == "850.00"
    yesterday = TODAY - timedelta(days=1)
    backdated = add_price(
        world["c"]["owner"],
        world["procs"]["FILL"],
        "specialist",
        70_000,
        on=yesterday,
        branch=world["branch"].pk,
    )
    assert backdated.status_code == 201, backdated.json()
    again = world["c"]["reception"].get(f"/api/v1/invoices/{old['id']}/").json()
    assert again["total"] == "850.00"
    assert again["lines"][0]["unit_price"] == "850.00"


def test_the_center_row_prices_a_branch_that_has_none_of_its_own(world, make_user):
    """End to end through an invoice: SM has no rows of its own and is priced by the center row."""
    owner = world["c"]["owner"]
    assert add_price(owner, world["procs"]["FILL"], "specialist", 99_000).status_code == 201
    sm = sm_branch()
    sm_doctor = make_user("doctor", ["SM"])
    DoctorBilling.objects.create(doctor=sm_doctor, grade=DoctorGrade.objects.get(code="specialist"))
    sm_client = logged_in_client(make_user("reception", ["SM"]))
    shift = sm_client.post(
        "/api/v1/shifts/", {"branch": sm.pk, "opening_float": "0.00"}, format="json"
    )
    assert shift.status_code == 201, shift.json()
    patient = sm_client.post(
        "/api/v1/patients/",
        payload(full_name="مريض سموحة", phone_raw="0100 274 8900"),
        format="json",
    )
    assert patient.status_code == 201, patient.json()
    invoice = sm_client.post(
        "/api/v1/invoices/",
        {
            "patient": patient.json()["id"],
            "doctor": sm_doctor.pk,
            "lines": [{"procedure": world["procs"]["FILL"], "quantity": 1}],
        },
        format="json",
    )
    assert invoice.status_code == 201, invoice.json()
    assert invoice.json()["lines"][0]["unit_price"] == "990.00"
    resolved = pricing.newest_price(
        Procedure.objects.get(pk=world["procs"]["FILL"]),
        sm.pk,
        DoctorGrade.objects.get(code="specialist"),
        TODAY,
    )
    assert resolved is not None and resolved.branch_id is None


def test_a_price_queued_for_a_future_day_is_visible_next_to_the_current_one(world):
    owner = world["c"]["owner"]
    future = date(2027, 1, 1)
    queued = add_price(
        owner, world["procs"]["FILL"], "specialist", 120_000, on=future, branch=world["branch"].pk
    )
    assert queued.status_code == 201, queued.json()
    body = price_list(owner, world["branch"].pk).json()
    row = row_for(body, "FILL", "specialist")
    assert row["amount"] == "850.00"  # today's price is still the one that applies
    assert row["pending"] == {
        "amount": "1200.00",
        "effective_from": future.isoformat(),
        "source": "branch",
    }
    assert row_for(body, "RCT", "specialist")["pending"] is None


def test_the_quote_catalogue_names_where_its_number_came_from(world):
    """The quote and the book must not disagree about an inherited price (MONEY-RULES 4)."""
    owner = world["c"]["owner"]
    proc = Procedure.objects.create(code="IMP", name_ar="زرعة", category="زراعة")
    assert add_price(owner, proc.pk, "specialist", 500_000).status_code == 201  # center row
    rows = (
        world["c"]["reception"]
        .get(
            "/api/v1/billing/procedures/",
            {"branch": world["branch"].pk, "doctor": world["doctor"].pk},
        )
        .json()
    )
    inherited = next(r for r in rows if r["code"] == "IMP")
    assert inherited["unit_price"] == "5000.00"
    assert inherited["source"] == "center"
    own = next(r for r in rows if r["code"] == "FILL")
    assert own["source"] == "branch"


def test_a_json_number_amount_is_refused_with_the_same_code_as_a_bad_string(world):
    owner = world["c"]["owner"]
    body = {
        "procedure": world["procs"]["FILL"],
        "branch": world["branch"].pk,
        "grade": "specialist",
        "amount": 850,
        "effective_from": TODAY.isoformat(),
    }
    number = owner.post("/api/v1/billing/prices/", body, format="json")
    assert number.status_code == 400, number.json()
    assert number.json()["error"]["field_errors"]["amount"] == ["invalid_amount"]
    text = owner.post("/api/v1/billing/prices/", {**body, "amount": "8.5.0"}, format="json")
    assert text.status_code == 400
    assert text.json()["error"]["field_errors"]["amount"] == ["invalid_amount"]


def test_the_plan_read_is_bounded_by_the_dates_not_by_the_history(world, django_assert_num_queries):
    """Forty years of price changes must not make the price list read any bigger.

    The plan is two reads, each answering at most one row per service and grade (DISTINCT ON): the
    price in force and the one queued behind it. Nothing older than the price in force is loaded,
    so a clinic that changes prices monthly for years still reads two rows per cell.
    """
    owner = world["c"]["owner"]
    proc = Procedure.objects.create(code="PLAN", name_ar="خدمة لاختبار الخطة", category="اختبار")
    grade = DoctorGrade.objects.get(code="specialist")
    for year in range(1986, 2026):
        made = add_price(
            owner,
            proc.pk,
            "specialist",
            100_000 + year,
            on=date(year, 1, 1),
            branch=world["branch"].pk,
        )
        assert made.status_code == 201, made.json()
    queued = add_price(
        owner, proc.pk, "specialist", 250_000, on=date(2027, 1, 1), branch=world["branch"].pk
    )
    assert queued.status_code == 201, queued.json()

    with django_assert_num_queries(2):
        plan = pricing.price_plan(world["branch"].pk, TODAY)

    slot = plan[(proc.pk, grade.pk)]
    assert slot["current"].effective_from == date(2025, 1, 1)
    assert slot["current"].amount_pt == 100_000 + 2025
    assert slot["pending"].effective_from == date(2027, 1, 1)
    assert slot["pending"].amount_pt == 250_000


def test_a_queued_center_row_is_not_promised_to_a_branch_that_has_its_own(world):
    """A branch row outranks a center row whatever the date, so that queue can never apply."""
    owner = world["c"]["owner"]
    proc = Procedure.objects.create(code="QUEUE", name_ar="خدمة للطابور", category="اختبار")
    grade = DoctorGrade.objects.get(code="specialist")
    made = add_price(
        owner, proc.pk, "specialist", 90_000, on=date(2026, 1, 1), branch=world["branch"].pk
    )
    assert made.status_code == 201, made.json()
    center = add_price(owner, proc.pk, "specialist", 150_000, on=date(2027, 1, 1))
    assert center.status_code == 201, center.json()

    slot = pricing.price_plan(world["branch"].pk, TODAY)[(proc.pk, grade.pk)]
    assert slot["current"].branch_id == world["branch"].pk
    assert slot["pending"] is None


def test_a_queued_branch_row_behind_a_center_price_does_apply(world):
    """The reverse case: the branch has no row in force, so its queued row is a real change."""
    owner = world["c"]["owner"]
    proc = Procedure.objects.create(code="QUEUE2", name_ar="خدمة للطابور ٢", category="اختبار")
    grade = DoctorGrade.objects.get(code="specialist")
    center = add_price(owner, proc.pk, "specialist", 90_000, on=date(2026, 1, 1))
    assert center.status_code == 201, center.json()
    queued = add_price(
        owner, proc.pk, "specialist", 150_000, on=date(2027, 1, 1), branch=world["branch"].pk
    )
    assert queued.status_code == 201, queued.json()

    slot = pricing.price_plan(world["branch"].pk, TODAY)[(proc.pk, grade.pk)]
    assert slot["current"].branch_id is None
    assert slot["pending"].branch_id == world["branch"].pk
    assert slot["pending"].effective_from == date(2027, 1, 1)


def test_a_center_change_earlier_than_the_branchs_own_queued_row_still_shows(world):
    """Two queued changes: the earlier center one applies until the branch row takes over."""
    owner = world["c"]["owner"]
    proc = Procedure.objects.create(code="QUEUE3", name_ar="خدمة للطابور ٣", category="اختبار")
    grade = DoctorGrade.objects.get(code="specialist")
    center = add_price(owner, proc.pk, "specialist", 60_000, on=date(2027, 2, 3))
    assert center.status_code == 201, center.json()
    queued = add_price(
        owner, proc.pk, "specialist", 90_000, on=date(2027, 6, 3), branch=world["branch"].pk
    )
    assert queued.status_code == 201, queued.json()

    today = pricing.price_plan(world["branch"].pk, TODAY)[(proc.pk, grade.pk)]
    assert today["current"] is None
    assert today["pending"].branch_id is None
    assert today["pending"].effective_from == date(2027, 2, 3)

    # Once February has passed the center price is in force and June is the branch's own change.
    later = pricing.price_plan(world["branch"].pk, date(2027, 3, 1))[(proc.pk, grade.pk)]
    assert later["current"].branch_id is None
    assert later["current"].amount_pt == 60_000
    assert later["pending"].branch_id == world["branch"].pk
    assert later["pending"].effective_from == date(2027, 6, 3)
