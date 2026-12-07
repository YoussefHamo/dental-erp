"""MONEY-RULES 11, 14, 17 under real parallel transactions: real threads, real Postgres."""

from __future__ import annotations

import threading

import pytest
from django.db import connection

from apps.billing.models import Invoice, Payment, RefundRequest, Shift
from apps.billing.services import invoices, payments, refunds, shifts
from apps.billing.services.common import net_paid
from apps.billing.tests.helpers import issued, line, open_shift, pay
from apps.core.errors import DomainError

pytestmark = pytest.mark.django_db(transaction=True)

# The reason an owner or branch manager writes when closing a drawer that still owes money
# (MONEY-RULES 17). A cashier cannot close one on their own word, so a test that needs a close to
# happen with an unpaid bill on the drawer closes it as the manager, on this reason.
OWING_CLOSE_REASON = "الفاتورة لسه عليها باقي، والمدير قافل الدرج"

# A wall-clock limit on a busy machine, not a money rule: the subject of these tests is what the
# database does with two calls at once, so a slow host must not read as a race. The join is longer
# than the barrier, so a worker that misses the barrier is reported as hung rather than as a crash.
BARRIER_TIMEOUT = 120
JOIN_TIMEOUT = 180


def run_parallel(jobs):
    """Run every callable at the same instant. Returns [(ok, value_or_code)] in job order."""
    barrier = threading.Barrier(len(jobs))
    out: list = [None] * len(jobs)

    def worker(i, job):
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            out[i] = (True, job())
        except DomainError as exc:
            out[i] = (False, exc.code)
        except Exception as exc:  # a deadlock or integrity error must fail the test loudly
            out[i] = (False, f"CRASH {type(exc).__name__}: {exc}")
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    [t.start() for t in threads]
    [t.join(timeout=JOIN_TIMEOUT) for t in threads]
    hung = [i for i, o in enumerate(out) if o is None]
    assert not hung, f"worker(s) {hung} did not finish in {JOIN_TIMEOUT}s"
    crashed = [(i, o[1]) for i, o in enumerate(out) if not o[0] and str(o[1]).startswith("CRASH")]
    assert not crashed, (
        "a worker crashed, which is a harness or database failure and not a money result: "
        f"{crashed}"
    )
    return out


def pay_job(user, invoice_id, amount_pt, **kw):
    return lambda: payments.take_payment(
        user=user, invoice_id=invoice_id, method="cash", amount_pt=amount_pt, **kw
    )


def test_run_parallel_names_a_crashed_worker_and_says_it_is_not_a_money_result():
    """A crash inside a worker is a harness failure: the message must not read like a refusal."""

    def boom():
        raise ValueError("the fixture went missing")

    with pytest.raises(AssertionError) as caught:
        run_parallel([boom])
    assert "ValueError" in str(caught.value)
    assert "harness" in str(caught.value)


def test_11_two_cashiers_paying_the_same_invoice_never_overpay(world):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    inv = issued(world)  # 850.00
    u1, u2 = world["users"]["reception"], world["users"]["reception2"]
    out = run_parallel([pay_job(u1, inv["id"], 50_000), pay_job(u2, inv["id"], 50_000)])
    assert sorted(o[0] for o in out) == [False, True], out
    assert [o[1] for o in out if not o[0]] == ["overpayment"]
    assert net_paid(inv["id"]) == 50_000 and Payment.objects.count() == 1


def test_11_many_parallel_payments_add_up_to_exactly_the_total(world):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    open_shift(world, "manager")
    inv = issued(world, lines=[line(world, "EXAM", 4)])  # 600.00
    users = [world["users"][k] for k in ("reception", "reception2", "manager")]
    jobs = [pay_job(users[i % 3], inv["id"], 10_000) for i in range(10)]
    out = run_parallel(jobs)
    assert sum(1 for o in out if o[0]) == 6, out
    # Once the invoice is exactly settled the refusal names that (invoice_settled); one that
    # would overshoot a partially paid invoice is an overpayment.
    assert {o[1] for o in out if not o[0]} <= {"overpayment", "invoice_settled"}
    assert {o[1] for o in out if not o[0]} != set()
    assert net_paid(inv["id"]) == Invoice.objects.get(pk=inv["id"]).total_pt == 60_000


def test_11_the_same_payment_posted_twice_at_once_is_two_payments_only_if_it_fits(world):
    """No idempotency key exists, so a double click is two payments: the cap is the protection."""
    open_shift(world)
    inv = issued(world)  # 850.00
    u = world["users"]["reception"]
    out = run_parallel([pay_job(u, inv["id"], 85_000), pay_job(u, inv["id"], 85_000)])
    assert sum(1 for o in out if o[0]) == 1 and net_paid(inv["id"]) == 85_000


def test_39_five_desks_asking_at_once_get_one_ask_and_four_answers(world):
    """The unique constraint is the rule; a lost race is a 409, never a 500 (reviewer, 6 Dec)."""
    open_shift(world, "reception")
    inv = issued(world)
    pay(world, inv["id"], 30_000)
    pid = Payment.objects.get().pk
    u = world["users"]["reception"]
    out = run_parallel(
        [
            lambda: refunds.request_refund(user=u, payment_id=pid, amount_pt=10_000, reason="سبب")
            for _ in range(5)
        ]
    )
    assert sum(1 for o in out if o[0]) == 1, out
    assert {o[1] for o in out if not o[0]} == {"refund_already_requested"}
    assert RefundRequest.objects.count() == 1


def test_14_one_approval_is_paid_out_once_even_if_the_desk_double_clicks(world):
    """One open ask per payment means the race is on the payout, not on the asking.

    Six clicks on «صرف الاسترداد» for the same approval: the request row lock is what makes one of
    them money and the other five a refusal (MONEY-RULES 39)."""
    open_shift(world, "reception")
    inv = issued(world)
    pay(world, inv["id"], 30_000)
    pid = Payment.objects.get().pk
    asked = world["c"]["reception"].post(
        "/api/v1/refund-requests/new/",
        {"payment": pid, "amount": "100.00", "reason": "سبب"},
        format="json",
    )
    assert asked.status_code == 201, asked.json()
    rid = asked.json()["id"]
    refunds.approve_refund(user=world["users"]["auditor"], request_id=rid)
    u = world["users"]["reception"]
    out = run_parallel([lambda: refunds.execute_refund(user=u, request_id=rid) for _ in range(6)])
    assert sum(1 for o in out if o[0]) == 1, out
    assert {o[1] for o in out if not o[0]} <= {"refund_not_approved"}
    assert Payment.objects.filter(kind="refund").count() == 1
    assert net_paid(inv["id"]) == 20_000


@pytest.mark.parametrize("round_", range(12))
def test_17_a_payment_and_a_shift_close_in_flight_never_lose_money(world, round_):
    """A drawer that still owes closes on the manager's written reason (MONEY-RULES 17), so the
    close here is an override: the bill on the drawer is issued and unpaid. What this test is about
    is the serialisation on the shift row - the payment is either in the close or refused with
    `no_open_shift` - not who signs the close, so the closer is the manager and the reason is on
    the record."""
    s = open_shift(world, "reception", float_pt=10_000)
    inv = issued(world)
    u = world["users"]["reception"]
    manager = world["users"]["manager"]
    out = run_parallel(
        [
            pay_job(u, inv["id"], 10_000),
            lambda: shifts.close_shift(
                user=manager,
                shift_id=s["id"],
                counted_cash_pt=0,
                override_reason=OWING_CLOSE_REASON,
            ),
        ]
    )
    shift = Shift.objects.get(pk=s["id"])
    assert shift.closed_at is not None, out  # the close itself always succeeds
    in_shift = list(Payment.objects.filter(shift=shift))
    paid_ok, why = out[0]
    if paid_ok:
        assert len(in_shift) == 1 and in_shift[0].received_at <= shift.closed_at
        assert shift.expected_cash_pt == 10_000 + 10_000, "the close dropped a payment"
    else:
        assert why == "no_open_shift" and in_shift == []
        assert shift.expected_cash_pt == 10_000 and net_paid(inv["id"]) == 0
    assert shift.variance_pt == shift.counted_cash_pt - shift.expected_cash_pt
    assert shift.totals["cash_collected_pt"] == sum(p.amount_pt for p in in_shift)


def test_17_a_payment_already_in_the_drawer_is_in_the_close(world):
    """The other order of that race, on purpose: the payment commits first, then the close runs.

    The threaded test above only ever reaches one arm - the close wins the row and the payment is
    refused - so nothing there pins that a committed payment is in the snapshot the close writes.
    This is that arm, deterministically. Mutating the close's expected total to drop the cash turns
    it red.
    """
    s = open_shift(world, "reception", float_pt=10_000)
    inv = issued(world)
    u, manager = world["users"]["reception"], world["users"]["manager"]
    payments.take_payment(user=u, invoice_id=inv["id"], method="cash", amount_pt=10_000)
    shifts.close_shift(
        user=manager,
        shift_id=s["id"],
        counted_cash_pt=20_000,
        override_reason=OWING_CLOSE_REASON,
    )
    shift = Shift.objects.get(pk=s["id"])
    assert shift.expected_cash_pt == 20_000, "the close dropped a payment already in the drawer"
    assert shift.totals["cash_collected_pt"] == 10_000
    assert shift.variance_pt == 0


@pytest.mark.parametrize("round_", range(6))
def test_17_a_late_collection_racing_the_close_of_the_invoices_shift_is_never_in_the_closed_shift(
    world, round_
):
    s1 = open_shift(world, "reception")
    s2 = open_shift(world, "reception2")
    inv = issued(world, "reception")
    u2, manager = world["users"]["reception2"], world["users"]["manager"]
    # s1 still owes: the bill it issued is unpaid, so only the manager's written reason closes it
    # (MONEY-RULES 17). The race under test is the late collection against that close.
    out = run_parallel(
        [
            pay_job(u2, inv["id"], 10_000),
            lambda: shifts.close_shift(
                user=manager,
                shift_id=s1["id"],
                counted_cash_pt=0,
                override_reason=OWING_CLOSE_REASON,
            ),
        ]
    )
    assert out[0][0], out  # the payment goes through either way: it is in shift 2
    row = Payment.objects.get()
    assert row.shift_id == s2["id"]
    closed = Shift.objects.get(pk=s1["id"])
    assert closed.totals["cash_collected_pt"] == 0
    # flagged late exactly when the close won the race
    assert row.late_collection == (row.received_at > closed.closed_at)


@pytest.mark.parametrize("round_", range(8))
def test_15_cashiers_paying_into_each_others_shifts_do_not_deadlock(world, round_):
    open_shift(world, "reception")
    open_shift(world, "reception2")
    a = issued(world, "reception")
    b = issued(world, "reception2")
    u1, u2 = world["users"]["reception"], world["users"]["reception2"]
    out = run_parallel([pay_job(u1, b["id"], 10_000), pay_job(u2, a["id"], 10_000)])
    assert all(o[0] for o in out), out


def test_invoice_numbers_are_unique_and_gap_free_under_parallel_creation(world):
    from apps.patients.models import Patient

    open_shift(world)
    u = world["users"]["reception"]
    patient = Patient.objects.get(pk=world["patient"])

    def make():
        d = invoices.create_draft(
            user=u,
            patient=patient,
            doctor_id=world["doctor"].pk,
            lines=[invoices.LineIn(procedure_id=world["procs"]["EXAM"])],
        )
        assert d.number is None  # a draft has no number
        return invoices.issue(user=u, invoice_id=d.pk).number

    out = run_parallel([make for _ in range(8)])
    numbers = sorted(o[1] for o in out if o[0])
    assert numbers == [f"INV-MI-{i:06d}" for i in range(1, 9)], out
