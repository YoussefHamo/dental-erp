"""The money move behind an approved undo (MONEY-RULES 37)."""

from __future__ import annotations

import pytest
from django.utils import timezone

from apps.appointments.services.schedule import CAIRO
from apps.billing.models import (
    Advance,
    AdvanceUse,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    LineKind,
    PatientCredit,
    Shift,
)
from apps.billing.money import parse_egp
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.common import advance_remaining_pt, paid_toward
from apps.billing.tests.helpers import open_shift, pay
from apps.chart.models import ToothEntry, UndoStatus
from apps.chart.services import apply_undo, request_undo
from apps.core.errors import InvariantViolation
from apps.patients.models import Patient
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 720 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def patient(world):
    body = payload(full_name="هالة سامي", phone_raw=next(_phones))
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


@pytest.fixture
def completed(world, patient, priced_type):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": priced_type.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return ToothEntry.objects.get(pk=r.json()["id"])


def invoiced(world, patient, entry, issue=True):
    """The bill the entry is on, 3000.00.

    A completion no longer waits for someone to bill it: it joins the patient's open draft, or
    issues its own numbered bill when there is no draft. So the bill is found through the entry,
    and reception issues the draft when the test wants an issued one."""
    entry.refresh_from_db()
    inv = entry.invoice_line.invoice
    # The desk is open for the rest of the test: paying, issuing and undoing all need a drawer.
    open_shift(world, "reception")
    if issue and inv.status == InvoiceStatus.DRAFT:
        i = world["c"]["reception"].post(f"/api/v1/invoices/{inv.pk}/issue/")
        assert i.status_code == 200, i.json()
        inv.refresh_from_db()
    return inv


def complete(world, patient, priced_type, tooth="17"):
    """A completion that issues its own bill: what the doctor does at the chair."""
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": tooth,
            "procedure_type": priced_type.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return ToothEntry.objects.get(pk=r.json()["id"])


def deposit(world, patient, amount_pt):
    r = world["c"]["reception"].post(
        "/api/v1/advances/",
        {
            "patient": patient,
            "method": "cash",
            "amount": f"{amount_pt // 100}.{amount_pt % 100:02d}",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return Advance.objects.get(pk=r.json()["id"])


def draft_before_completion(world, patient):
    """The draft the desk was already building by hand when the doctor finished.

    Made through the ORM on purpose: the API has no way to open an empty draft, and this is a
    real state, not a shortcut around one. A completion joins the draft a person is assembling
    instead of issuing its own bill, and that person decides when it issues (rule 30, Youssef
    6 Dec). The premise of the draft tests below is exactly that."""
    p = Patient.objects.get(pk=patient)
    return Invoice.objects.create(
        patient=p,
        payer_type=p.payer_type,
        company_id=p.company_id,
        medical_card_number=p.medical_card_number,
        branch_id=p.branch_id,
        doctor_id=world["doctor"].pk,
        shift=None,
        invoice_date=timezone.localdate(),
        created_by=world["users"]["reception"],
        updated_by=world["users"]["reception"],
    )


def approve(world, entry, reason="السن الغلط", who="manager", with_shift=True):
    undo = request_undo(user=world["doctor"], entry=entry, reason=reason)
    actor = world["users"][who]
    if with_shift and who != "owner":
        open_shift(world, who)
    return apply_undo(user=actor, undo=undo)


def assert_paper(world, invoice_id):
    """Every printed number agrees, on the invoice payload and on the receipt (rule 37).

    The printed lines sum to الإجمالي, and الإجمالي - الخصم = المطلوب. Run after every operation
    in this suite, so drift cannot come back through any one of them."""
    docs = [world["c"]["reception"].get(f"/api/v1/invoices/{invoice_id}/").json()]
    rec = world["c"]["reception"].get(f"/api/v1/invoices/{invoice_id}/receipt/")
    if rec.status_code == 200:
        docs.append(rec.json())
    else:
        # A receipt exists only for money collected: nothing collected, no receipt to check
        # (Main, 5 Dec: the server refuses it too, not just the screen).
        assert rec.status_code == 409, rec.json()
    for doc in docs:
        charges = sum(parse_egp(ln["total"]) for ln in doc["lines"] if not ln["is_reversal"])
        reversals = sum(parse_egp(ln["total"]) for ln in doc["lines"] if ln["is_reversal"])
        assert charges - reversals == parse_egp(doc["gross"]), doc
        assert parse_egp(doc["gross"]) - parse_egp(doc["discount"]) == parse_egp(doc["total"]), doc
        if "net" in doc["lines"][0]:
            # The screen's الصافي column: the net the data carries, and it sums to المطلوب.
            nets = sum(
                parse_egp(ln["net"]) if not ln["is_reversal"] else -parse_egp(ln["net"])
                for ln in doc["lines"]
            )
            assert nets == parse_egp(doc["total"]), doc


def test_an_undo_after_the_bill_was_voided_needs_no_shift_and_writes_no_line(world, completed):
    """A purely clinical correction on a bill that no longer exists.

    A completion always leaves the entry on a bill now, so "never billed" cannot happen; what a
    desk does hit is the bill being voided before the doctor asks to undo. The bill is gone, the
    money is back in the patient's balance, so no money moves and no shift is asked for. The
    approval flow is the same, because the audit is the point."""
    bill = completed.invoice_line.invoice
    open_shift(world, "reception")
    v = world["c"]["manager"].post(
        f"/api/v1/invoices/{bill.pk}/void/", {"reason": "اتعملت بالغلط"}, format="json"
    )
    assert v.status_code == 200, v.json()
    completed.refresh_from_db()
    assert completed.invoice_line_id is None
    before = patient_balance_pt(world["users"]["owner"], completed.patient_id)
    assert before == 300_000  # back in the balance, unbilled again
    undo = approve(world, completed, with_shift=False)
    assert undo.status == UndoStatus.APPROVED
    assert undo.reversal_line is None
    assert not PatientCredit.objects.exists()
    completed.refresh_from_db()
    assert completed.status == "planned"
    assert completed.gross_pt is None
    assert completed.patient_share_pt == 0
    assert completed.completed_by is None
    # The freeze survives on the undo row, column for column.
    assert undo.gross_pt == 300_000
    assert undo.patient_share_pt == 300_000
    assert undo.price_source == "cash"
    assert undo.price_id is not None
    assert undo.completed_by_id == world["doctor"].pk
    assert patient_balance_pt(world["users"]["owner"], completed.patient_id) == 0


def test_an_issued_unpaid_invoice_gets_a_reversal_beside_the_charge(world, patient, completed):
    inv = invoiced(world, patient, completed)
    charge = completed.invoice_line
    undo = approve(world, completed)
    inv.refresh_from_db()
    assert inv.gross_pt == 0
    assert inv.total_pt == 0
    charge.refresh_from_db()
    assert charge.total_pt == 300_000  # the charge is never touched
    assert charge.kind == LineKind.CHARGE
    reversal = undo.reversal_line
    assert reversal.kind == LineKind.REVERSAL
    assert reversal.reversal_of_id == charge.pk
    assert reversal.unit_price_pt == charge.unit_price_pt
    assert reversal.total_pt == 300_000
    assert reversal.name_ar == charge.name_ar
    assert reversal.reversal_shift_id is not None
    assert not PatientCredit.objects.exists()
    assert patient_balance_pt(world["users"]["owner"], patient) == 0
    assert_paper(world, inv.pk)


def test_a_paid_invoice_leaves_a_credit_for_the_difference(world, patient, completed):
    inv = invoiced(world, patient, completed)
    assert pay(world, inv.pk, 300_000).status_code == 201
    undo = approve(world, completed)
    inv.refresh_from_db()
    assert inv.total_pt == 0
    credit = PatientCredit.objects.get(undo_request=undo)
    assert credit.amount_pt == 300_000
    assert credit.invoice_id == inv.pk
    assert credit.shift_id == undo.reversal_line.reversal_shift_id
    # Rule 11 at every instant: the excess was moved to the credit in the same transaction.
    assert patient_balance_pt(world["users"]["owner"], patient) == -300_000
    assert_paper(world, inv.pk)


def test_a_partly_paid_invoice_credits_only_what_was_overpaid(world, patient, completed):
    inv = invoiced(world, patient, completed)
    assert pay(world, inv.pk, 100_000).status_code == 201
    approve(world, completed)
    inv.refresh_from_db()
    assert inv.total_pt == 0
    credit = PatientCredit.objects.get()
    assert credit.amount_pt == 100_000
    assert patient_balance_pt(world["users"]["owner"], patient) == -100_000
    assert_paper(world, inv.pk)


def test_a_draft_loses_the_line_and_is_recomputed(world, patient, priced_type):
    # The desk was building this bill by hand, so the completion joined it instead of issuing.
    draft_before_completion(world, patient)
    completed = complete(world, patient, priced_type)
    inv = invoiced(world, patient, completed, issue=False)
    charge_id = completed.invoice_line_id
    undo = approve(world, completed, with_shift=False)  # a draft moves no money: no shift
    inv.refresh_from_db()
    assert inv.status == "draft"
    assert inv.total_pt == 0
    assert inv.lines.count() == 0
    assert InvoiceLine.all_objects.get(pk=charge_id).is_deleted  # soft: the history stays
    assert undo.reversal_line is None
    assert not PatientCredit.objects.exists()


def test_a_bill_that_took_a_payment_still_needs_a_drawer(world, patient, completed):
    """The undo gives back money the bill took, so it needs a drawer to record it on.

    The old fixture built the bill through from-completed; a completion issues its own bill now,
    so the payment goes on that one and the refusal this asserts is the one that still exists."""
    inv = completed.invoice_line.invoice
    open_shift(world, "reception")
    assert pay(world, inv.pk, 100_000).status_code == 201
    assert paid_toward(inv.pk) == 100_000
    # Not the actor's and not the branch's: no open shift anywhere in the branch.
    Shift.objects.filter(branch_id=inv.branch_id, closed_at__isnull=True).update(
        closed_at=timezone.now()
    )
    undo = request_undo(user=world["doctor"], entry=completed, reason="بلا شفت")
    before_total = inv.total_pt
    with pytest.raises(InvariantViolation) as caught:
        apply_undo(user=world["users"]["manager"], undo=undo)
    assert caught.value.code == "no_open_shift"
    assert "مفيش شفت مفتوح في الفرع" in str(caught.value)
    undo.refresh_from_db()
    assert undo.status == UndoStatus.REQUESTED
    inv.refresh_from_db()
    assert inv.total_pt == before_total
    completed.refresh_from_db()
    assert completed.status == "completed"
    assert not PatientCredit.objects.exists()
    assert not InvoiceLine.objects.filter(kind=LineKind.REVERSAL).exists()


def test_an_issued_bill_that_took_nothing_needs_no_drawer(world, patient, completed):
    """Rule 37 asks for a drawer only when the undo gives money back.

    The completion's own bill has taken nothing, so reversing its charge moves no cash and the
    doctor is not sent hunting for a cashier's open drawer to undo his own wrong tooth."""
    inv = completed.invoice_line.invoice
    assert inv.status == InvoiceStatus.ISSUED
    assert paid_toward(inv.pk) == 0
    Shift.objects.filter(branch_id=inv.branch_id, closed_at__isnull=True).update(
        closed_at=timezone.now()
    )
    undo = request_undo(user=world["doctor"], entry=completed, reason="السن الغلط")
    applied = apply_undo(user=world["doctor"], undo=undo)
    inv.refresh_from_db()
    assert (inv.gross_pt, inv.total_pt) == (0, 0)
    reversal = applied.reversal_line
    assert reversal.kind == LineKind.REVERSAL
    assert reversal.reversal_of_id == completed.invoice_line_id
    # No drawer carried it, because it moved no cash out of one.
    assert reversal.reversal_shift_id is None
    assert not PatientCredit.objects.exists()
    completed.refresh_from_db()
    assert completed.status == "planned"
    assert patient_balance_pt(world["users"]["owner"], patient) == 0
    assert_paper(world, inv.pk)


def test_a_bill_that_took_a_deposit_still_needs_a_drawer(world, patient, priced_type):
    """A deposit applied to the bill is money the bill took, so its undo needs a drawer too."""
    open_shift(world, "reception")
    deposit(world, patient, 50_000)
    entry = complete(world, patient, priced_type, tooth="17")
    inv = entry.invoice_line.invoice
    assert paid_toward(inv.pk) == 50_000  # the deposit, applied by the issue (rule 31)
    Shift.objects.filter(branch_id=inv.branch_id, closed_at__isnull=True).update(
        closed_at=timezone.now()
    )
    undo = request_undo(user=world["doctor"], entry=entry, reason="بلا شفت")
    with pytest.raises(InvariantViolation) as caught:
        apply_undo(user=world["users"]["manager"], undo=undo)
    assert caught.value.code == "no_open_shift"
    assert not InvoiceLine.objects.filter(kind=LineKind.REVERSAL).exists()


def test_a_deposit_settled_undo_gives_the_deposit_back_and_takes_it_again(
    world, patient, priced_type
):
    """Each source goes back where it came from: a deposit returns to the advance, not a credit.

    A credit waits for a human to apply it, so a deposit parked as credit looks like an unpaid
    visit next time. Releasing the AdvanceUse rows puts it back where the next bill finds it."""
    open_shift(world, "reception")
    advance = deposit(world, patient, 100_000)
    entry = complete(world, patient, priced_type, tooth="17")
    inv = entry.invoice_line.invoice
    assert AdvanceUse.objects.get(invoice=inv, is_deleted=False).amount_pt == 100_000
    assert advance_remaining_pt(advance) == 0
    undo = request_undo(user=world["doctor"], entry=entry, reason="السن الغلط")
    applied = apply_undo(user=world["doctor"], undo=undo)
    inv.refresh_from_db()
    assert (inv.gross_pt, inv.total_pt) == (0, 0)
    assert applied.reversal_line.kind == LineKind.REVERSAL
    assert not AdvanceUse.objects.filter(invoice=inv, is_deleted=False).exists()
    assert advance_remaining_pt(advance) == 100_000  # back on the deposit, whole
    assert not PatientCredit.objects.exists()  # nothing paid in cash, so nothing is a credit
    assert patient_balance_pt(world["users"]["owner"], patient) == -100_000  # rule 32: unchanged
    # And the next completion takes the deposit again, with no one applying it by hand.
    again = complete(world, patient, priced_type, tooth="18")
    assert (
        AdvanceUse.objects.filter(invoice=again.invoice_line.invoice, is_deleted=False)
        .get()
        .amount_pt
        == 100_000
    )
    assert advance_remaining_pt(advance) == 0


def test_a_mixed_bill_splits_into_a_credit_and_the_deposit_back(world, patient, priced_type):
    """500 cash and 500 deposit on one bill: the undo gives back 500 of each, and they add up."""
    open_shift(world, "reception")
    advance = deposit(world, patient, 50_000)
    entry = complete(world, patient, priced_type, tooth="17")
    inv = entry.invoice_line.invoice
    assert pay(world, inv.pk, 50_000).status_code == 201
    assert paid_toward(inv.pk) == 100_000
    undo = request_undo(user=world["doctor"], entry=entry, reason="السن الغلط")
    apply_undo(user=world["doctor"], undo=undo)
    inv.refresh_from_db()
    assert inv.total_pt == 0
    assert advance_remaining_pt(advance) == 50_000
    credit = PatientCredit.objects.get()
    assert credit.amount_pt == 50_000
    assert credit.invoice_id == inv.pk
    # The two halves are the 1,000.00 the patient handed over, each in its own form.
    assert credit.amount_pt + advance_remaining_pt(advance) == 100_000
    assert_paper(world, inv.pk)


def test_the_branch_shift_carries_a_deciding_doctors_undo(world, patient, completed):
    """A doctor runs no drawer: the reception request he confirms lands on the branch's shift."""
    invoiced(world, patient, completed)
    branch_shift = Shift.objects.get(branch_id=completed.branch_id, closed_at__isnull=True)
    undo = request_undo(user=world["users"]["reception"], entry=completed, reason="ما اتعملش")
    applied = apply_undo(user=world["doctor"], undo=undo)
    assert applied.reversal_line.reversal_shift_id == branch_shift.pk
    assert applied.reversal_line.reversal_shift.user_id != world["doctor"].pk


def test_the_actors_own_open_shift_wins(world, patient, completed):
    """A cashier undoing their own work stays on their own drawer, not the branch's other one."""
    invoiced(world, patient, completed)
    branch_shift = Shift.objects.get(branch_id=completed.branch_id, closed_at__isnull=True)
    own = open_shift(world, "manager")
    undo = request_undo(user=world["doctor"], entry=completed, reason="السن الغلط")
    applied = apply_undo(user=world["users"]["manager"], undo=undo)
    assert applied.reversal_line.reversal_shift_id != branch_shift.pk
    own_shift = Shift.objects.get(user=world["users"]["manager"], closed_at__isnull=True)
    assert applied.reversal_line.reversal_shift_id == own_shift.pk
    assert own is not None


def test_a_closed_shift_never_moves(world, patient, completed):
    """Pay in shift A, close and review it, undo in shift B: A's numbers are identical."""
    inv = invoiced(world, patient, completed)
    shift_a = world["c"]["reception"].get("/api/v1/shifts/").json()["results"][0]
    assert pay(world, inv.pk, 300_000).status_code == 201
    closed = world["c"]["reception"].post(
        f"/api/v1/shifts/{shift_a['id']}/close/", {"counted_cash": "3000.00"}, format="json"
    )
    assert closed.status_code == 200, closed.json()
    snapshot = {k: closed.json()[k] for k in ("expected_cash", "counted_cash", "variance")}
    r = world["c"]["manager"].post(f"/api/v1/shifts/{shift_a['id']}/review/")
    assert r.status_code == 200, r.json()
    undo = approve(world, completed)
    again = world["c"]["manager"].get(f"/api/v1/shifts/{shift_a['id']}/").json()
    assert {k: again[k] for k in ("expected_cash", "counted_cash", "variance")} == snapshot
    assert undo.reversal_line.reversal_shift_id != shift_a["id"]
    credit = PatientCredit.objects.get(undo_request=undo)
    assert credit.shift_id == undo.reversal_line.reversal_shift_id


def test_an_invoice_discount_over_the_reversed_gross_blocks_the_undo(world, patient, completed):
    """Rule 3 would break, and an issued invoice's discount is never recomputed."""
    inv = invoiced(world, patient, completed)
    # Gross 3000.00 with a 1500.00 invoice discount: reversing the only line would leave the
    # discount above what the lines leave. The state is set directly; the discount flow itself
    # is covered in apps/billing.
    Invoice.objects.filter(pk=inv.pk).update(
        invoice_discount_pt=150_000, discount_pt=150_000, total_pt=150_000
    )
    undo = request_undo(user=world["doctor"], entry=completed, reason="السن الغلط")
    open_shift(world, "manager")
    with pytest.raises(InvariantViolation) as caught:
        apply_undo(user=world["users"]["manager"], undo=undo)
    assert caught.value.code == "invoice_discount_blocks_undo"
    undo.refresh_from_db()
    assert undo.status == UndoStatus.REQUESTED


def test_a_decided_request_cannot_be_applied_again(world, completed):
    undo = approve(world, completed)
    with pytest.raises(InvariantViolation) as caught:
        apply_undo(user=world["users"]["owner"], undo=undo)
    assert caught.value.code == "undo_not_requested"


def test_a_later_completion_freezes_anew(world, patient, completed, priced_type):
    approve(world, completed)
    completed.refresh_from_db()
    assert completed.status == "planned"
    r = world["c"]["doctor"].patch(
        f"/api/v1/chart/entries/{completed.pk}/", {"status": "completed"}, format="json"
    )
    assert r.status_code == 200, r.json()
    completed.refresh_from_db()
    assert completed.status == "completed"
    assert completed.gross_pt == 300_000
    assert completed.patient_share_pt == 300_000


def test_a_draft_edit_relinks_the_entry_and_the_undo_uses_the_live_line(
    world, patient, priced_type
):
    """The reviewer's sequence: edit the draft, issue, pay, undo - the live line rules."""
    # The desk was already drafting by hand, so the completion joined that draft; the edit below
    # is the desk rewriting the line it just got, on the same tooth.
    draft_before_completion(world, patient)
    completed = complete(world, patient, priced_type, tooth="16")
    inv = invoiced(world, patient, completed, issue=False)
    proc = completed.procedure_type.billing_procedure_id
    r = world["c"]["manager"].put(
        f"/api/v1/invoices/{inv.pk}/",
        {
            "doctor": world["doctor"].pk,
            "lines": [
                {
                    "procedure": proc,
                    "quantity": 1,
                    "tooth": "16",
                    "discount": "2.00",
                    "discount_reason": "تسوية بسيطة",
                }
            ],
        },
        format="json",
    )
    assert r.status_code == 200, r.json()
    completed.refresh_from_db()
    live = completed.invoice_line
    assert live is not None and not live.is_deleted
    assert live.total_pt == 299_800  # 3000.00 minus the 2.00 line discount, the rewritten line
    i = world["c"]["reception"].post(f"/api/v1/invoices/{inv.pk}/issue/")
    assert i.status_code == 200, i.json()
    assert pay(world, inv.pk, 650).status_code == 201
    undo = approve(world, completed)
    inv.refresh_from_db()
    assert inv.total_pt == 0
    assert undo.reversal_line.total_pt == 299_800
    credit = PatientCredit.objects.get(undo_request=undo)
    assert credit.amount_pt == 650
    assert_paper(world, inv.pk)


def test_a_stale_line_pointer_refuses_honestly_and_writes_nothing(world, patient, completed):
    inv = invoiced(world, patient, completed)
    completed.invoice_line.delete()  # soft: history an old pointer could name
    undo = request_undo(user=world["doctor"], entry=completed, reason="السن الغلط")
    before_total = inv.total_pt
    with pytest.raises(InvariantViolation) as caught:
        apply_undo(user=world["users"]["manager"], undo=undo)
    assert caught.value.code == "entry_invoice_line_stale"
    inv.refresh_from_db()
    assert inv.total_pt == before_total
    completed.refresh_from_db()
    assert completed.status == "completed"
    assert not PatientCredit.objects.exists()


def test_the_printed_lines_sum_to_the_gross_and_the_credit_is_its_own_row(
    world, patient, completed
):
    """The reviewer's paper rule: the printed lines add up to الإجمالي, and المتبقي is never
    negative - the excess is a credit row the patient can see."""
    inv = invoiced(world, patient, completed)
    assert pay(world, inv.pk, 300_000).status_code == 201
    approve(world, completed)
    body = world["c"]["reception"].get(f"/api/v1/invoices/{inv.pk}/").json()
    charges = sum(parse_egp(ln["total"]) for ln in body["lines"] if not ln["is_reversal"])
    reversals = sum(parse_egp(ln["total"]) for ln in body["lines"] if ln["is_reversal"])
    assert charges - reversals == parse_egp(body["gross"])
    assert any(ln["is_reversal"] and ln["kind"] == "reversal" for ln in body["lines"])
    assert body["remaining"] == "0.00"
    assert body["credit"] == "3000.00"
    assert body["paid_state"] == "paid"
    receipt = world["c"]["reception"].get(f"/api/v1/invoices/{inv.pk}/receipt/").json()
    r_charges = sum(parse_egp(ln["total"]) for ln in receipt["lines"] if not ln["is_reversal"])
    r_reversals = sum(parse_egp(ln["total"]) for ln in receipt["lines"] if ln["is_reversal"])
    assert r_charges - r_reversals == parse_egp(receipt["gross"])
    assert receipt["remaining"] == "0.00"
    assert receipt["credit"] == "3000.00"


def test_a_reversed_charge_takes_its_line_discount_with_it(world, patient, priced_type):
    """The reviewer's case: a 2.00 line discount on an 850 charge, issued 848, paid 6.50, undone.

    The discount belonged to the charge; when the charge is reversed the discount goes too, so
    the paper reads 848.00 and -848.00 under الإجمالي 0.00, الخصم 0.00, المطلوب 0.00 - never
    two lines summing to zero under a gross of 2.00."""
    # The desk was already drafting by hand, so the completion joined that draft; the edit below
    # is the desk rewriting the line it just got, on the same tooth.
    draft_before_completion(world, patient)
    completed = complete(world, patient, priced_type, tooth="16")
    inv = invoiced(world, patient, completed, issue=False)
    proc = completed.procedure_type.billing_procedure_id
    r = world["c"]["manager"].put(
        f"/api/v1/invoices/{inv.pk}/",
        {
            "doctor": world["doctor"].pk,
            "lines": [
                {
                    "procedure": proc,
                    "quantity": 1,
                    "tooth": "16",
                    "discount": "2.00",
                    "discount_reason": "تسوية بسيطة",
                }
            ],
        },
        format="json",
    )
    assert r.status_code == 200, r.json()
    i = world["c"]["reception"].post(f"/api/v1/invoices/{inv.pk}/issue/")
    assert i.status_code == 200, i.json()
    assert pay(world, inv.pk, 650).status_code == 201
    assert_paper(world, inv.pk)
    undo = approve(world, completed)
    inv.refresh_from_db()
    assert inv.gross_pt == 0 and inv.discount_pt == 0 and inv.total_pt == 0
    assert undo.reversal_line.total_pt == 299_800
    body = world["c"]["reception"].get(f"/api/v1/invoices/{inv.pk}/").json()
    assert body["gross"] == "0.00" and body["discount"] == "0.00" and body["total"] == "0.00"
    assert body["remaining"] == "0.00" and body["credit"] == "6.50"
    assert_paper(world, inv.pk)


def test_a_deposit_settled_undo_prints_the_same_way(world, patient, priced_type):
    """A deposit taken before the completion pays the bill the completion issues.

    The old version of this test took the deposit after the completion and then made a second
    bill through from-completed to be the one the deposit landed on. A completion issues its own
    bill now, and a deposit applies to the first bill issued after it (rule 31), so the deposit
    is taken first and lands on the completion's bill. The undo then returns it to the deposit
    rather than parking it as a credit (rule 37 as narrowed), and the printed paper is what this
    test has always been about: the same way, before and after."""
    open_shift(world, "reception")
    advance = deposit(world, patient, 300_000)
    completed = complete(world, patient, priced_type)
    inv = completed.invoice_line.invoice
    assert inv.status == InvoiceStatus.ISSUED
    assert paid_toward(inv.pk) == 300_000
    assert_paper(world, inv.pk)
    approve(world, completed)
    inv.refresh_from_db()
    assert inv.total_pt == 0
    assert not PatientCredit.objects.exists()
    assert advance_remaining_pt(advance) == 300_000
    assert_paper(world, inv.pk)


def test_paying_a_settled_invoice_says_settled_not_too_much(world, patient, completed):
    inv = invoiced(world, patient, completed)
    assert pay(world, inv.pk, 300_000).status_code == 201
    approve(world, completed)
    r = pay(world, inv.pk, 100)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "invoice_settled"
    assert r.json()["error"]["details"]["credit_pt"] == 300_000


def test_the_statement_names_the_credit_and_prints_the_real_balance(world, patient, completed):
    """The reviewer's case: an undo leaves money in the clinic's hands. The statement carries the
    credit as its own line, and the balance it prints is the balance the app reports."""
    from apps.billing.services.statement import patient_statement

    inv = invoiced(world, patient, completed)
    assert pay(world, inv.pk, 300_000).status_code == 201
    approve(world, completed)
    credit = PatientCredit.objects.get()

    data = patient_statement(patient)

    assert [r["kind"] for r in data["rows"]] == ["charge", "reversal", "payment", "credit"]
    credit_rows = [r for r in data["rows"] if r["kind"] == "credit"]
    assert len(credit_rows) == 1
    assert credit_rows[0]["amount_pt"] == credit.amount_pt == 300_000
    # The clinic's day, not UTC's: a credit written at 00:30 in Cairo belongs to that day.
    assert credit_rows[0]["date"] == credit.created_at.astimezone(CAIRO).date().isoformat()
    assert credit_rows[0]["counts"] is False
    assert data["totals"]["remaining_pt"] == patient_balance_pt(world["users"]["owner"], patient)
    assert data["totals"]["remaining_pt"] == -300_000


def test_a_part_undo_keeps_the_charge_and_names_only_the_overpayment(world, patient, priced_type):
    """Two procedures on one bill, both paid, one undone: the charge that stands still stands, the
    reversal takes back the one that went, and the 3000 the clinic now holds is a credit line."""
    from apps.billing.services.statement import patient_statement

    draft_before_completion(world, patient)
    first = complete(world, patient, priced_type, tooth="16")
    complete(world, patient, priced_type, tooth="17")
    inv = invoiced(world, patient, first)
    assert inv.total_pt == 600_000
    assert pay(world, inv.pk, 600_000).status_code == 201
    approve(world, first)
    inv.refresh_from_db()
    assert inv.total_pt == 300_000
    assert PatientCredit.objects.get().amount_pt == 300_000

    data = patient_statement(patient)

    # The money's own order: both charges, the reversal that cancels one of them, then the
    # payment, and the credit last, naming the excess the payment left behind.
    assert [r["kind"] for r in data["rows"]] == [
        "charge",
        "charge",
        "reversal",
        "payment",
        "credit",
    ]
    assert data["rows"][-1]["counts"] is False
    assert [r["balance_pt"] for r in data["rows"]] == [
        300_000,
        600_000,
        300_000,
        -300_000,
        -300_000,
    ]
    assert data["totals"] == {"charged_pt": 300_000, "paid_pt": 600_000, "remaining_pt": -300_000}
    assert data["totals"]["remaining_pt"] == patient_balance_pt(world["users"]["owner"], patient)
