"""A late answer that also edits the total (Youssef, 7 Dec).

The reviewer's rule: the total on the card can be edited for this one procedure, and the money
splits between the company and the patient on it. Until now an edited total on a completed
procedure was editable and ignored, which is the worst of both: the card showed a number the bill
never used. Here the edited total moves the price itself, in the same adjustment row the re-split
already writes, and the card, the bill and the claim all read that one sum.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.billing.models import Invoice, InvoiceLine, InvoiceStatus, Procedure, ProcedurePrice
from apps.billing.selectors import patient_balance_pt
from apps.billing.services.completed import (
    company_share_pt,
    create_draft_from_entries,
    gross_pt,
    patient_share_pt,
)
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.chart.models import ProcedureType, ToothEntry
from apps.chart.services import record_entry, set_entry_status
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import (
    ApprovalRequest,
    ApprovalStatus,
    Company,
    CompanyKind,
    EntryAdjustment,
)
from apps.insurance.services.approvals import claim_band, entry_money
from apps.patients.models import Patient
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0123 400 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def world(billing_world):  # noqa: F811
    billing_world["c"]["auditor"] = logged_in_client(billing_world["users"]["owner"])
    return billing_world


@pytest.fixture
def reviewer(make_user):
    return logged_in_client(make_user("insurance_auditor", ["MI"]))


@pytest.fixture
def priced_type(world):
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=300_000,
        effective_from=date(2026, 6, 1),
    )
    kind, _ = ProcedureType.objects.get_or_create(
        code="composite1",
        defaults={"name_ar": "كمبوزيت كلاس 1", "color": "#2563EB", "sort": 0},
    )
    ProcedureType.objects.filter(pk=kind.pk).update(billing_procedure=procedure)
    kind.refresh_from_db()
    return kind


def company_patient(world, coverage="100.00"):
    """A price-list company patient: 2500.00 for this procedure, whatever the cash list says."""
    company = Company.objects.create(name=f"شركة قائمة {coverage}", kind=CompanyKind.PRICE_LIST)
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    body = payload(
        full_name="سلمى محمود فؤاد",
        phone_raw=next(_phones),
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0700",
        coverage_percent=coverage,
    )
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return company, r.json()["id"]


def completed(world, priced_type, patient_id):
    """A procedure asked at planning, answered, and completed: its money is frozen."""
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    first = world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/").json()["id"]
    return entry, first


def ask_again(world, entry):
    r = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "مراجعة تانية"},
        format="json",
    )
    assert r.status_code in (200, 201), r.json()
    return r.json()["id"]


def decide(reviewer, request_id, **body):
    return reviewer.post(f"/api/v1/approvals/{request_id}/decide/", body, format="json")


def test_an_edited_total_on_a_completed_procedure_moves_the_money(world, priced_type, reviewer):
    """The blocker the reviewer stopped: the total he edits is the price from then on."""
    _, patient_id = company_patient(world)
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2500.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (250_000, 250_000, 0)

    second = ask_again(world, entry)
    r = decide(reviewer, second, total_amount="3000.00", insurance_amount="1800.00")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()

    # the freeze is untouched: the money moves in the row beside it
    assert entry.gross_pt == 250_000
    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.gross_delta_pt, row.company_share_delta_pt, row.patient_share_delta_pt) == (
        50_000,
        -70_000,
        120_000,
    )
    # one sum, read by everything: the edited total, the company's share, and the patient's rest
    assert entry_money(entry) == (300_000, 180_000, 120_000)
    assert gross_pt(entry) == 300_000
    assert company_share_pt(entry) == 180_000
    assert patient_share_pt(entry) == 120_000
    assert claim_band(entry) == "share"


def test_the_card_reads_the_edited_total_from_the_money_not_the_override(
    world, priced_type, reviewer
):
    _, patient_id = company_patient(world)
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2500.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    second = ask_again(world, entry)
    decide(reviewer, second, total_amount="3000.00", insurance_amount="1800.00")

    listed = reviewer.get("/api/v1/approvals/?status=partial").json()
    card = next(a for a in listed if a["id"] == second)
    assert Decimal(card["total_amount"]) == Decimal("3000.00")
    assert Decimal(card["company_amount"]) == Decimal("1800.00")
    assert Decimal(card["patient_amount"]) == Decimal("1200.00")
    assert card["total_overridden"] is True


def test_the_bill_shows_the_same_three_figures_as_the_card(world, priced_type, reviewer):
    """Card and bill agree by construction: both read the freeze plus the adjustments."""
    _, patient_id = company_patient(world)
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2500.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    second = ask_again(world, entry)
    decide(reviewer, second, total_amount="3000.00", insurance_amount="1800.00")

    listed = reviewer.get("/api/v1/approvals/?status=partial").json()
    card = next(a for a in listed if a["id"] == second)
    bills = world["c"]["reception"].get(f"/api/v1/patients/{patient_id}/billable/").json()
    bill = next(b for b in bills if b["id"] == entry.pk)
    assert bill["gross"] == card["total_amount"]
    assert bill["company_share"] == card["company_amount"]
    assert bill["patient_share"] == card["patient_amount"]

    # and the invoice made from it charges the patient exactly that share
    from apps.billing.services.shifts import open_shift

    open_shift(user=world["users"]["reception"], branch_id=world["branch"].pk, opening_float_pt=0)
    invoice = create_draft_from_entries(
        user=world["users"]["reception"],
        patient=Patient.objects.get(pk=patient_id),
        entry_ids=[entry.pk],
    )
    assert invoice.total_pt == 120_000
    assert invoice.lines.get().total_pt == 120_000


def test_an_edited_total_the_company_carries_whole_is_green(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2500.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    second = ask_again(world, entry)
    r = decide(reviewer, second, total_amount="2000.00", insurance_amount="2000.00")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    assert entry_money(entry) == (200_000, 200_000, 0)
    assert claim_band(entry) == "full"


def test_a_late_edited_total_bills_the_extra_beside_the_first_bill(world, priced_type, reviewer):
    """The line already on a bill is never edited: the extra is a second charge beside it."""
    _, patient_id = company_patient(world, coverage="90.00")
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2250.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.patient_share_pt == 25_000
    first_bill = Invoice.objects.get(patient_id=patient_id, status=InvoiceStatus.ISSUED)
    first_line = first_bill.lines.get()
    assert first_line.total_pt == 25_000

    second = ask_again(world, entry)
    r = decide(reviewer, second, total_amount="3000.00", insurance_amount="2700.00")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    assert entry_money(entry) == (300_000, 270_000, 30_000)
    # the first bill is exactly as it was
    first_bill.refresh_from_db()
    first_line.refresh_from_db()
    assert first_line.total_pt == 25_000
    assert first_bill.total_pt == 25_000
    # and the extra 50.00 the patient now owes is on a bill of its own
    others = [
        line
        for line in InvoiceLine.objects.filter(invoice__patient_id=patient_id).exclude(
            pk=first_line.pk
        )
    ]
    assert len(others) == 1
    assert others[0].total_pt == 5_000


def test_an_edited_total_that_owes_the_patient_money_is_recorded_beside_the_bill(
    world, priced_type, reviewer
):
    """A later answer that leaves the patient owing less is recorded, never refused (Main, 8 Dec).

    The bill that is already out stays exactly as printed, the drop sits beside it in its own
    adjustment row, and his balance follows that row. Handing money back is the refund path's job
    only when he has actually paid: here he has not, so nothing but the balance moves.
    """
    _, patient_id = company_patient(world, coverage="90.00")
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2250.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    owner = world["users"]["owner"]
    bill = Invoice.objects.get(patient_id=patient_id, status=InvoiceStatus.ISSUED)
    bill_number, bill_total = bill.number, bill.total_pt
    assert (bill_total, patient_balance_pt(owner, patient_id)) == (25_000, 25_000)

    second = ask_again(world, entry)
    r = decide(reviewer, second, total_amount="2000.00", insurance_amount="1900.00")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    assert entry_money(entry) == (200_000, 190_000, 10_000)
    row = EntryAdjustment.objects.get(entry=entry)
    assert (row.company_share_delta_pt, row.patient_share_delta_pt) == (-35_000, -15_000)
    # The printed bill did not move, and what he owes is what he still owes it.
    bill.refresh_from_db()
    assert (bill.number, bill.total_pt) == (bill_number, bill_total)
    assert patient_balance_pt(owner, patient_id) == 10_000


def test_typing_the_total_the_row_already_shows_is_not_an_edit(world, priced_type, reviewer):
    """The screen sends the total only when it changed; a sent figure equal to it marks nothing."""
    _, patient_id = company_patient(world)
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    request_id = (
        world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/").json()["id"]
    )
    r = decide(reviewer, request_id, total_amount="2500.00", insurance_amount="2000.00")
    assert r.status_code == 200, r.json()
    assert r.json()["total_overridden"] is False
    assert Decimal(r.json()["total_amount"]) == Decimal("2500.00")
    assert Decimal(r.json()["patient_amount"]) == Decimal("500.00")


def test_a_total_with_no_share_typed_prices_a_planned_procedure(world, priced_type, reviewer):
    """A field that was sent is never dropped in silence (Main, 7 Dec).

    A total on its own is a decision: it prices this procedure and the company's percentage splits
    it. Nothing is refused, nothing is lost.
    """
    _, patient_id = company_patient(world, coverage="80.00")
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    request_id = (
        world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/").json()["id"]
    )
    r = decide(reviewer, request_id, total_amount="3000.00")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert Decimal(body["total_amount"]) == Decimal("3000.00")
    assert Decimal(body["company_amount"]) == Decimal("2400.00")
    assert Decimal(body["patient_amount"]) == Decimal("600.00")
    assert body["total_overridden"] is True
    # the total is on the record, not just in the answer
    stored = ApprovalRequest.objects.get(pk=request_id)
    assert stored.total_override_pt == 300_000
    assert stored.approved_amount_pt == 240_000
    # and the completion freezes at the edited total, split the same way
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        300_000,
        240_000,
        60_000,
    )
    # the list every other patient is priced from is untouched
    assert ProcedurePrice.objects.get(company__isnull=False).amount_pt == 250_000


def test_a_total_with_no_share_typed_moves_a_completed_procedure(world, priced_type, reviewer):
    """The same total alone, arriving after the freeze: the money moves and the edit is marked."""
    _, patient_id = company_patient(world, coverage="80.00")
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2000.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        250_000,
        200_000,
        50_000,
    )

    second = ask_again(world, entry)
    r = decide(reviewer, second, total_amount="3000.00")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert Decimal(body["total_amount"]) == Decimal("3000.00")
    assert Decimal(body["company_amount"]) == Decimal("2400.00")
    assert Decimal(body["patient_amount"]) == Decimal("600.00")
    assert body["total_overridden"] is True
    entry.refresh_from_db()
    assert entry.gross_pt == 250_000  # the freeze is untouched
    assert entry_money(entry) == (300_000, 240_000, 60_000)
    assert ApprovalRequest.objects.get(pk=second).total_override_pt == 300_000
    assert claim_band(entry) == "share"


def test_the_shares_of_an_adjustment_must_add_up_to_the_price_change(world, priced_type, reviewer):
    """The database refuses a row whose shares do not account for the total it moved."""
    _, patient_id = company_patient(world)
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2500.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    with pytest.raises(IntegrityError), transaction.atomic():
        EntryAdjustment.objects.create(
            entry=entry,
            company_share_delta_pt=-100,
            patient_share_delta_pt=100,
            gross_delta_pt=5_000,
            created_by=world["doctor"],
        )


def test_a_total_on_its_own_with_a_zero_share_is_a_rejection(world, priced_type, reviewer):
    """Nothing for the company is a rejection, not a partial.

    The figures were right and the band was wrong: a total sent on its own for a company that
    carries none of it came back partial with 0.00 beside the total (reviewer, 7 Dec). The amount
    is read the same way a typed insurance amount is read - zero is a rejection - and the patient
    carries the whole edited total.
    """
    _, patient_id = company_patient(world, coverage="0.00")
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    request_id = (
        world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/").json()["id"]
    )

    r = decide(reviewer, request_id, total_amount="3000.00", reason="الكارت مش مغطي الإجراء")

    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["status"] == ApprovalStatus.REJECTED
    assert Decimal(body["company_amount"]) == Decimal("0.00")
    # A rejection sets no total of its own (the rule the override lives under), so the row reads
    # the book price and the patient carries all of it.
    assert Decimal(body["patient_amount"]) == Decimal(body["total_amount"]) == Decimal("2500.00")
    stored = ApprovalRequest.objects.get(pk=request_id)
    assert stored.approved_amount_pt == 0
    assert stored.total_override_pt == 300_000
    # the colour the chart paints comes from the money too, and it is the same red
    assert claim_band(entry) == "rejected"
    # and the completion freezes the book price, none of it on the company
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        250_000,
        0,
        250_000,
    )


def test_a_frozen_row_that_does_not_add_up_is_refused_by_name(world, priced_type, reviewer):
    """Main, 8 Dec: no silent repair, no invented share, and no 500.

    The row this answer writes is measured against what the procedure carries, so when the frozen
    shares do not add up to their own price no honest row exists. The answer is refused by name and
    the row is repaired awake.
    """
    _, patient_id = company_patient(world, coverage="80.00")
    entry, first = completed(world, priced_type, patient_id)
    decide(reviewer, first, insurance_amount="2000.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        250_000,
        200_000,
        50_000,
    )
    ToothEntry.objects.filter(pk=entry.pk).update(patient_share_pt=80_000)
    second = ask_again(world, entry)
    for answer in ({"company_percent": "60"}, {"insurance_amount": "1500.00"}):
        r = decide(reviewer, second, **answer)
        assert r.status_code == 409, (answer, r.json())
        assert r.json()["error"]["code"] == "frozen_money_does_not_add_up"
    # Nothing was written beside the freeze, and the request is still waiting for an answer.
    assert EntryAdjustment.objects.filter(entry=entry).count() == 0
    assert ApprovalRequest.objects.get(pk=second).status == ApprovalStatus.REQUESTED
