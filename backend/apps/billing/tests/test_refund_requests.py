"""MONEY-RULES 39: a refund is two people and two steps.

The desk asks, مراجع الشركات answers, the desk pays out. An approval is a promise the clinic made,
so it stays visible until it is paid or canceled, and it is never cash.
"""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.billing.models import Payment, RefundRequest, RefundStatus
from apps.billing.tests.helpers import (
    approve_refund,
    code_of,
    issued,
    open_shift,
    pay,
    pay_refund,
    refund_request,
)
from apps.core.tests.helpers import logged_in_client


def _payment(world, amount_pt=50_000) -> int:
    inv = issued(world)
    pay(world, inv["id"], amount_pt)
    return Payment.objects.get().pk


def test_39_an_approved_refund_nobody_paid_is_visible_and_is_not_cash(world):
    s = open_shift(world)
    pid = _payment(world)
    asked = refund_request(world, pid, 20_000, reason="استرداد زيادة")
    assert asked.status_code == 201, asked.json()
    assert approve_refund(world, asked.json()["id"]).status_code == 200
    # No money moved: one payment row, and the drawer is untouched.
    assert Payment.objects.count() == 1
    drawer = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert drawer["cash_refunded"] == "0.00" and drawer["expected_cash"] == "500.00"
    # The promise rides on the invoice and on the patient's money list.
    inv_id = Payment.objects.get().invoice_id
    detail = world["c"]["reception"].get(f"/api/v1/invoices/{inv_id}/").json()
    assert detail["refund_requests"][0]["status"] == "approved"
    assert detail["refund_requests"][0]["amount"] == "200.00"
    assert detail["pending_refund"] == {
        "id": asked.json()["id"],
        "amount": "200.00",
        "approved_at": detail["refund_requests"][0]["decided_at"],
    }
    rows = world["c"]["reception"].get(f"/api/v1/invoices/?patient={world['patient']}").json()
    assert rows[0]["pending_refund"]["amount"] == "200.00"
    # Once it is paid, the promise is gone and the drawer carries it.
    assert pay_refund(world, asked.json()["id"]).status_code == 200
    after = world["c"]["reception"].get(f"/api/v1/invoices/{inv_id}/").json()
    assert after["pending_refund"] is None
    drawer = world["c"]["reception"].get(f"/api/v1/shifts/{s['id']}/").json()
    assert drawer["cash_refunded"] == "200.00" and drawer["expected_cash"] == "300.00"


def test_39_the_approver_never_pays_his_own_approval_even_the_owner(world):
    open_shift(world)
    pid = _payment(world)
    rid = refund_request(world, pid, 10_000).json()["id"]
    # The owner holds every right by construction; he still cannot approve and pay the same ask.
    owner = world["c"]["owner"]
    assert (
        owner.post(
            f"/api/v1/refund-requests/{rid}/decide/", {"decision": "approve"}, format="json"
        ).status_code
        == 200
    )
    refused = owner.post(f"/api/v1/refund-requests/{rid}/pay/", {}, format="json")
    assert refused.status_code == 403 and code_of(refused) == "refund_approver_cannot_pay"
    assert Payment.objects.filter(kind="refund").count() == 0
    assert pay_refund(world, rid).status_code == 200


def test_39_nobody_answers_their_own_ask(world):
    open_shift(world)
    pid = _payment(world)
    own = world["c"]["owner"].post(
        "/api/v1/refund-requests/new/",
        {"payment": pid, "amount": "10.00", "reason": "سبب"},
        format="json",
    )
    assert own.status_code == 201
    refused = world["c"]["owner"].post(
        f"/api/v1/refund-requests/{own.json()['id']}/decide/",
        {"decision": "approve"},
        format="json",
    )
    assert refused.status_code == 403 and code_of(refused) == "refund_self_decision"
    assert refund_request(world, pid, 10_000).status_code == 409  # one open ask per payment


def test_39_rejecting_needs_the_reason_and_frees_the_payment_for_a_new_ask(world):
    open_shift(world)
    pid = _payment(world)
    rid = refund_request(world, pid, 10_000).json()["id"]
    no_note = world["c"]["auditor"].post(
        f"/api/v1/refund-requests/{rid}/decide/", {"decision": "reject"}, format="json"
    )
    assert no_note.status_code == 400 and code_of(no_note) == "refund_note_required"
    answered = world["c"]["auditor"].post(
        f"/api/v1/refund-requests/{rid}/decide/",
        {"decision": "reject", "note": "مفيش موافقة شركة"},
        format="json",
    )
    assert answered.status_code == 200 and answered.json()["status"] == "rejected"
    assert answered.json()["decision_note"] == "مفيش موافقة شركة"
    assert refund_request(world, pid, 10_000).status_code == 201


def test_39_the_manager_cancels_an_uncollected_approval_with_a_reason(world):
    open_shift(world)
    pid = _payment(world)
    rid = refund_request(world, pid, 50_000).json()["id"]
    assert approve_refund(world, rid).status_code == 200
    # The desk cannot take the promise back; the manager can, with a reason.
    assert (
        world["c"]["reception"]
        .post(f"/api/v1/refund-requests/{rid}/cancel/", {"note": "المريض مشي"}, format="json")
        .status_code
        == 403
    )
    no_note = world["c"]["manager"].post(
        f"/api/v1/refund-requests/{rid}/cancel/", {"note": "   "}, format="json"
    )
    assert no_note.status_code == 400 and code_of(no_note) == "refund_note_required"
    done = world["c"]["manager"].post(
        f"/api/v1/refund-requests/{rid}/cancel/",
        {"note": "المريض مشي ومطلبش الفلوس"},
        format="json",
    )
    assert done.status_code == 200 and done.json()["status"] == "canceled"
    assert done.json()["cancel_note"] == "المريض مشي ومطلبش الفلوس"
    # The money is free again, and no refund row was ever written.
    assert Payment.objects.filter(kind="refund").count() == 0
    assert refund_request(world, pid, 50_000).status_code == 201


def test_39_the_voucher_is_the_record_and_the_print_is_recorded(world):
    open_shift(world)
    pid = _payment(world)
    rid = refund_request(world, pid, 10_000).json()["id"]
    assert approve_refund(world, rid).status_code == 200
    early = world["c"]["reception"].post(
        f"/api/v1/refund-requests/{rid}/voucher/", {}, format="json"
    )
    assert early.status_code == 409 and code_of(early) == "refund_not_paid"
    paid = pay_refund(world, rid).json()
    assert paid["voucher_print_count"] == 0 and paid["voucher_last_printed_at"] is None
    assert paid["voucher_first_printed_at"] is None
    first = world["c"]["reception"].post(
        f"/api/v1/refund-requests/{rid}/voucher/", {}, format="json"
    )
    assert first.status_code == 200
    assert first.json()["voucher_print_count"] == 1 and first.json()["voucher_last_printed_at"]
    assert first.json()["voucher_first_printed_by"]["full_name"]
    # A reprint names the person who pulled that copy, not the one who printed the original.
    again = world["c"]["manager"].post(f"/api/v1/refund-requests/{rid}/voucher/", {}, format="json")
    assert again.status_code == 200, again.json()
    assert again.json()["voucher_print_count"] == 2
    assert again.json()["voucher_last_printed_by"]["id"] == world["users"]["manager"].pk
    assert again.json()["voucher_first_printed_by"]["id"] == world["users"]["reception"].pk
    # The paper itself: a refund voucher names who approved it, and it is its own document.
    refund_row = Payment.objects.filter(kind="refund").get()
    receipt = (
        world["c"]["reception"]
        .get(f"/api/v1/invoices/{refund_row.invoice_id}/receipt/?payment={refund_row.pk}")
        .json()
    )
    assert receipt["title"] == "إيصال استرداد"
    assert receipt["payment"]["voucher"] is True
    assert receipt["payment"]["approved_by"] and receipt["payment"]["approved_at"]
    assert receipt["payment"]["amount"] == "100.00"


def test_39_one_open_ask_per_payment_is_a_database_rule(world):
    open_shift(world)
    pid = _payment(world)
    first = refund_request(world, pid, 10_000).json()["id"]
    row = RefundRequest.objects.get(pk=first)
    with pytest.raises(IntegrityError), transaction.atomic():
        RefundRequest.objects.create(
            branch=row.branch,
            invoice=row.invoice,
            payment=row.payment,
            amount_pt=1000,
            reason="سبب",
            requested_by=row.requested_by,
        )
    # An answered ask does not block a new one.
    assert approve_refund(world, first).status_code == 200
    assert pay_refund(world, first).status_code == 200
    assert refund_request(world, pid, 10_000).status_code == 201


def test_39_a_cashier_queue_is_their_own_drawers(world, make_user):
    """A refund on someone else's payment is not this cashier's business (MONEY-RULES 38)."""
    open_shift(world, "reception")
    pid = _payment(world)
    assert refund_request(world, pid, 10_000).status_code == 201
    other = logged_in_client(make_user("reception", ["MI"]))
    assert other.get("/api/v1/refund-requests/").json()["results"] == []
    # The reviewer sees every ask in his branches, whichever drawer took the money.
    assert len(world["c"]["auditor"].get("/api/v1/refund-requests/").json()["results"]) == 1
    # And the branch manager does too.
    assert len(world["c"]["manager"].get("/api/v1/refund-requests/").json()["results"]) == 1


def test_39_the_reviewer_queue_carries_what_he_checks(world):
    open_shift(world)
    pid = _payment(world)
    assert refund_request(world, pid, 12_500, reason="خدمة اتلغت").status_code == 201
    row = world["c"]["auditor"].get("/api/v1/refund-requests/").json()["results"][0]
    assert row["status"] == RefundStatus.REQUESTED
    assert row["amount"] == "125.00" and row["reason"] == "خدمة اتلغت"
    assert row["patient"]["full_name"] and row["patient"]["file_number"].startswith("MI-")
    assert row["invoice"]["number"] and row["payment"]["method"] == "cash"
    assert row["payment"]["amount"] == "500.00" and row["payment"]["received_at"]
    assert row["requested_by"]["full_name"] and row["requested_at"]
    assert row["can_decide"] is True and row["can_execute"] is False
    assert row["can_cancel"] is False  # the reviewer does not cancel; the manager does
    # The reviewer carries reception's set now (owner, 7 Dec), so he asks as well as answers. Asking
    # is all it is: his own ask is one he cannot decide, and one he decided is one he cannot pay out
    # (rule 39 stays two people).
    inv = issued(world)
    pay(world, inv["id"], 50_000)
    second = Payment.objects.latest("pk").pk
    own = refund_request(world, second, 10_000, who="auditor", reason="سبب")
    assert own.status_code == 201, own.json()
    refused = world["c"]["auditor"].post(
        f"/api/v1/refund-requests/{own.json()['id']}/decide/",
        {"decision": "approve"},
        format="json",
    )
    assert refused.status_code == 403 and code_of(refused) == "refund_self_decision"
