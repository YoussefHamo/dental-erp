"""The money source at completion: MONEY-RULES 27-32 and the company kinds (Youssef 58900725)."""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import Invoice, Procedure, ProcedurePrice
from apps.billing.services import pricing, statement
from apps.billing.tests.helpers import code_of
from apps.chart.models import ProcedureType, ToothEntry
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import Company, CompanyKind
from apps.insurance.services import companies
from apps.patients.tests.helpers import payload

_phones = iter(f"0122 700 {n:04d}" for n in range(1000, 9999))


def link(world, ctype, code="FILL", amount_pt=300_000, on=date(2026, 6, 1)):
    """Link the chart's composite1 type to a priced billing procedure of 3000.00."""
    procedure = Procedure.objects.get(pk=world["procs"][code])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=amount_pt,
        effective_from=on,
    )
    ProcedureType.objects.filter(pk=ctype.pk).update(billing_procedure=procedure)
    ctype.refresh_from_db()
    return procedure


def corporate_patient(world, company, card="NC-2026-0099"):
    body = payload(
        full_name="مروة عبد الرحمن",
        phone_raw=next(_phones),
        payer_type="corporate",
        company=company.pk,
        medical_card_number=card,
    )
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def complete(world, patient_id, ctype, tooth="16"):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient_id}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": tooth,
            "procedure_type": ctype.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    return ToothEntry.objects.get(pk=r.json()["id"])


def test_a_percent_company_carries_its_percent_of_the_center_price(world, ctype):
    """3000.00 service, 20% company: company 600.00, patient 2400.00 (voice 58900725)."""
    link(world, ctype)
    company = Company.objects.create(name="أكسا", kind=CompanyKind.PERCENT, share_percent_bp=2000)
    entry = complete(world, corporate_patient(world, company), ctype)
    assert entry.gross_pt == 300_000
    assert entry.coverage_percent_bp == 2000
    assert entry.company_share_percent_bp == 2000
    assert entry.company_share_pt == 60_000
    assert entry.patient_share_pt == 240_000
    assert entry.price_source == "cash"
    assert entry.priced_at is not None


def test_a_price_list_company_pays_its_own_listed_price(world, ctype):
    procedure = link(world, ctype)
    company = Company.objects.create(name="شركة النيل", kind=CompanyKind.PRICE_LIST)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    entry = complete(world, corporate_patient(world, company), ctype)
    assert entry.gross_pt == 250_000
    assert entry.company_share_pt == 250_000
    assert entry.patient_share_pt == 0
    assert entry.coverage_percent_bp == 10_000  # the card covers the whole listed price
    assert entry.company_share_percent_bp is None  # a price-list company has no percent of its own
    assert entry.price_source == "company"


def test_a_cash_patient_pays_the_whole_price(world, ctype):
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    assert entry.gross_pt == 300_000
    assert entry.company_share_pt == 0
    assert entry.patient_share_pt == 300_000
    assert entry.coverage_percent_bp is None  # a cash patient is covered by nobody
    assert entry.company_share_percent_bp is None


def test_the_price_is_frozen_when_the_list_changes_later(world, ctype):
    procedure = link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=500_000,
        effective_from=date(2026, 12, 1),
    )
    entry.refresh_from_db()
    assert entry.gross_pt == 300_000
    assert entry.patient_share_pt == 300_000


def test_a_percent_company_refuses_a_price_row(world):
    company = Company.objects.create(name="أكسا", kind=CompanyKind.PERCENT, share_percent_bp=2000)
    with pytest.raises(Exception) as exc:
        pricing.add_price(
            user=world["users"]["owner"],
            procedure_id=world["procs"]["FILL"],
            branch_id=world["branch"].pk,
            grade_code="specialist",
            amount_pt=100_000,
            effective_from=date(2026, 1, 1),
            company_id=company.pk,
        )
    assert getattr(exc.value, "code", "") == "percent_company_has_no_price_list"


def test_a_price_list_company_cannot_turn_percent(world, ctype):
    procedure = link(world, ctype)
    company = Company.objects.create(name="شركة النيل", kind=CompanyKind.PRICE_LIST)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    with pytest.raises(Exception) as exc:
        companies.update_company(
            user=world["users"]["owner"],
            company_id=company.pk,
            changes={"kind": "percent", "share_percent_bp": 2000},
        )
    assert getattr(exc.value, "code", "") == "company_has_prices"


def test_completing_an_unpriced_procedure_type_is_refused(world, ctype):
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{world['patient']}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": ctype.pk,
            "status": "completed",
        },
        format="json",
    )
    assert r.status_code == 400, r.json()
    assert code_of(r) == "type_not_priced"
    assert ToothEntry.objects.filter(patient_id=world["patient"]).count() == 0


def test_a_second_completion_never_reprices(world, ctype):
    """Rule 28: the freeze happens once; a later price list cannot move it.

    The completion bills the procedure now, so it cannot be taken back and completed again at the
    new price: the entry stays frozen at 3000.00 and the bill that carries it does too, whatever
    the price list says afterwards."""
    from apps.billing.models import Invoice, InvoiceStatus

    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    bill_id = entry.invoice_line.invoice_id
    assert entry.invoice_line.total_pt == 300_000
    ProcedurePrice.objects.create(
        procedure=Procedure.objects.get(pk=world["procs"]["FILL"]),
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=500_000,
        effective_from=date(2026, 6, 2),
    )
    c = world["c"]["doctor"]
    left = c.patch(f"/api/v1/chart/entries/{entry.pk}/", {"status": "planned"}, format="json")
    assert left.status_code == 409 and code_of(left) == "entry_invoiced"
    # Completing an entry that is already completed is a no-op, not a reprice: the guard on the
    # price list below is what this test is about.
    again = c.patch(f"/api/v1/chart/entries/{entry.pk}/", {"status": "completed"}, format="json")
    assert again.status_code == 200, again.content
    entry.refresh_from_db()
    assert entry.status == "completed"
    assert entry.gross_pt == 300_000 and entry.patient_share_pt == 300_000
    bill = Invoice.objects.get(pk=bill_id)
    assert bill.status == InvoiceStatus.ISSUED
    assert bill.lines.get().total_pt == 300_000 and bill.total_pt == 300_000
    assert Invoice.objects.filter(patient_id=entry.patient_id, is_deleted=False).count() == 1


def test_a_doctors_wrong_tooth_leaves_the_draft_until_the_invoice_is_issued(world, ctype):
    """A mis-click in the chair is the doctor's to fix - while the bill is still a draft.

    Youssef, 5 Dec: the doctor must be able to take their own completion back while the invoice has
    not been issued and nothing has been paid. A completion with no draft open now issues its own
    bill, so the way out of a billed completion is voiding it, and that is what this pins: refused
    while the bill stands, released once it is voided.
    """
    from apps.billing.models import Invoice, InvoiceStatus
    from apps.billing.services.invoices import void
    from apps.chart.services import set_entry_status
    from apps.core.errors import InvariantViolation

    link(world, ctype)
    entry = complete(world, world["patient"], ctype)

    # The completion issued the bill itself: the doctor cannot take the charge back off it.
    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    assert bill.status == InvoiceStatus.ISSUED
    with pytest.raises(InvariantViolation) as exc:
        set_entry_status(user=world["doctor"], entry=entry, status="planned")
    assert exc.value.code == "entry_invoiced"
    entry.refresh_from_db()
    assert entry.status == "completed" and entry.invoice_line_id is not None

    # Voided, the bill no longer carries it: the entry is the doctor's again.
    void(user=world["users"]["owner"], invoice_id=bill.pk, reason="wrong tooth")
    entry.refresh_from_db()
    assert entry.invoice_line_id is None
    set_entry_status(user=world["doctor"], entry=entry, status="planned")
    entry.refresh_from_db()
    assert entry.status == "planned"


def test_the_completing_doctor_sets_the_grade_and_is_remembered(world, ctype):
    """A consultant records it and a specialist completes it: the specialist row prices it.

    MONEY-RULES 27: the grade is the completing doctor's, so 3000.00 and not the consultant's
    4000.00, and the entry remembers who completed it for the invoice line.
    """
    procedure = link(world, ctype, amount_pt=300_000)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["consultant"].billing.grade,
        amount_pt=400_000,
        effective_from=date(2026, 6, 1),
    )
    recorded = logged_in_client(world["consultant"]).post(
        f"/api/v1/patients/{world['patient']}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": ctype.pk,
            "status": "planned",
        },
        format="json",
    )
    assert recorded.status_code == 201, recorded.content
    entry_id = recorded.json()["id"]
    done = world["c"]["doctor"].patch(
        f"/api/v1/chart/entries/{entry_id}/", {"status": "completed"}, format="json"
    )
    assert done.status_code == 200, done.content
    entry = ToothEntry.objects.get(pk=entry_id)
    assert entry.doctor_id == world["consultant"].pk  # the recorder stays on the entry
    assert entry.completed_by_id == world["doctor"].pk
    assert entry.gross_pt == 300_000  # the specialist row, not the consultant's 4000.00
    assert entry.patient_share_pt == 300_000


def test_a_card_covering_eighty_percent_leaves_the_patient_the_rest(world, ctype):
    """Rule 33: coverage applies to the company's listed price; the patient pays the rest."""
    procedure = link(world, ctype, amount_pt=300_000)
    company = Company.objects.create(name="شركة الدلتا", kind=CompanyKind.PRICE_LIST)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    patient_id = corporate_patient(world, company, card="NC-2026-0101")
    card = world["c"]["manager"].patch(
        f"/api/v1/patients/{patient_id}/",
        {"coverage_percent": "80.00", "payer_change_reason": "خطاب الشركة"},
        format="json",
    )
    assert card.status_code == 200, card.content
    entry = complete(world, patient_id, ctype)
    assert entry.gross_pt == 250_000  # the company's listed price
    assert entry.coverage_percent_bp == 8_000
    assert entry.company_share_pt == 200_000
    assert entry.patient_share_pt == 50_000
    # The completion billed the patient's share itself: the bill carries the 500.00, not the
    # company's 2,000.00 and not the center's 3,000.00.
    from apps.billing.models import Invoice, InvoiceStatus

    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    assert bill.status == InvoiceStatus.ISSUED
    assert bill.lines.get().total_pt == 50_000
    assert bill.total_pt == 50_000


def test_changing_the_card_later_never_moves_a_frozen_price(world, ctype):
    procedure = link(world, ctype, amount_pt=300_000)
    company = Company.objects.create(name="شركة النيل", kind=CompanyKind.PRICE_LIST)
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        company=company,
        amount_pt=250_000,
        effective_from=date(2026, 1, 1),
    )
    patient_id = corporate_patient(world, company, card="NC-2026-0102")
    entry = complete(world, patient_id, ctype)
    assert (entry.company_share_pt, entry.patient_share_pt) == (250_000, 0)
    later = world["c"]["manager"].patch(
        f"/api/v1/patients/{patient_id}/",
        {"coverage_percent": "50.00", "payer_change_reason": "خطاب الشركة"},
        format="json",
    )
    assert later.status_code == 200, later.content
    entry.refresh_from_db()
    assert (entry.company_share_pt, entry.patient_share_pt) == (250_000, 0)
    assert entry.coverage_percent_bp == 10_000


def test_a_fully_covered_procedure_puts_nothing_on_the_patients_statement(world, ctype):
    """800.00 priced, the company covers all of it: the statement stays empty and no patient
    invoice is made (Youssef, 8 Dec - what the company approves and pays is not the patient's
    money, and the statement carries only what he pays)."""
    link(world, ctype, amount_pt=80_000)
    company = Company.objects.create(name="أكسا", kind=CompanyKind.PERCENT, share_percent_bp=10_000)
    patient_id = corporate_patient(world, company)
    entry = complete(world, patient_id, ctype)
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        80_000,
        80_000,
        0,
    )

    data = statement.patient_statement(patient_id)

    assert data["rows"] == []
    assert data["totals"] == {"charged_pt": 0, "paid_pt": 0, "remaining_pt": 0}
    assert not Invoice.objects.filter(patient_id=patient_id, lines__isnull=False).exists()


def test_a_cash_procedure_priced_at_zero_keeps_its_row_on_the_statement(world, ctype):
    """A 0.00 cash procedure is not a covered one: it keeps the row that says nothing was charged.

    The skip is keyed on the reason, not on the amount alone. A covered procedure leaves no row
    because the company carries the whole gross; a cash procedure at 0.00 has the same zero share
    for a different reason, and hiding its row would drop a charge the patient's statement should
    still show (reviewer, 8 Dec).
    """
    link(world, ctype, amount_pt=0)
    entry = complete(world, world["patient"], ctype)
    assert (entry.gross_pt or 0, entry.company_share_pt, entry.patient_share_pt) == (0, 0, 0)

    data = statement.patient_statement(world["patient"])

    assert [(r["kind"], r["amount_pt"]) for r in data["rows"]] == [("charge", 0)]
    assert data["totals"] == {"charged_pt": 0, "paid_pt": 0, "remaining_pt": 0}


def test_a_partly_covered_procedure_puts_only_the_patients_share_on_the_statement(world, ctype):
    """800.00 priced, the company approves and covers 500.00: the statement carries 300.00, not the
    gross (Youssef, 8 Dec)."""
    link(world, ctype, amount_pt=80_000)
    company = Company.objects.create(name="أكسا", kind=CompanyKind.PERCENT, share_percent_bp=6250)
    patient_id = corporate_patient(world, company)
    entry = complete(world, patient_id, ctype)
    assert (entry.gross_pt, entry.company_share_pt, entry.patient_share_pt) == (
        80_000,
        50_000,
        30_000,
    )

    data = statement.patient_statement(patient_id)

    assert [(r["kind"], r["amount_pt"]) for r in data["rows"]] == [("charge", 30_000)]
    assert data["totals"] == {"charged_pt": 30_000, "paid_pt": 0, "remaining_pt": 30_000}
