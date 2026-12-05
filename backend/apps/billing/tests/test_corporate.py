"""Corporate patients: MONEY-RULES 23 (price list per company), 24 (payer frozen on the invoice),
25 (no fallback to the cash price), 26 (payer change rules)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.billing.models import DoctorGrade, ProcedurePrice
from apps.billing.tests.helpers import code_of, draft, issued, line, open_shift, pay
from apps.core.models import AuditLog, Branch
from apps.insurance.models import Company
from apps.patients.tests.helpers import payload

CARD = "NC-2026-0042"


def add_company(name="شركة النيل", **extra) -> Company:
    return Company.objects.create(name=name, **extra)


def company_price(world, company, code, amount_pt, grade="specialist", on=date(2026, 1, 1)):
    from apps.billing.models import Procedure

    return ProcedurePrice.objects.create(
        procedure=Procedure.objects.get(pk=world["procs"][code]),
        branch=Branch.objects.get(code="MI"),
        grade=DoctorGrade.objects.get(code=grade),
        company=company,
        amount_pt=amount_pt,
        effective_from=on,
    )


_phones = iter(f"0111 530 {n:04d}" for n in range(1000, 9999))


def register(world, company, card=CARD, **extra):
    body = payload(
        full_name="هدى مصطفى سالم",
        phone_raw=next(_phones),
        payer_type="corporate",
        company=company.pk,
        medical_card_number=card,
        **extra,
    )
    return world["c"]["reception"].post("/api/v1/patients/", body, format="json")


@pytest.fixture
def corp(world):
    open_shift(world)
    nile = add_company()
    company_price(world, nile, "FILL", 50_000)
    company_price(world, nile, "EXAM", 5_000)
    r = register(world, nile)
    assert r.status_code == 201, r.json()
    return {**world, "nile": nile, "cpatient": r.json()["id"]}


def corp_draft(corp, lines=None, **extra):
    return draft(corp | {"patient": corp["cpatient"]}, lines=lines, **extra)


def test_rule23_corporate_lines_use_the_company_list_and_cash_is_untouched(corp):
    r = corp_draft(corp)
    assert r.status_code == 201, r.json()
    assert r.json()["lines"][0]["unit_price"] == "500.00"  # company list, not the cash 850.00
    cash = draft(corp)
    assert cash.json()["lines"][0]["unit_price"] == "850.00"


def test_rule23_company_lists_are_independent(corp):
    other = add_company("شركة الدلتا")
    company_price(corp, other, "FILL", 70_000)
    r = register(corp, other, card="DL-77770001")
    pid = r.json()["id"]
    d = draft(corp | {"patient": pid})
    assert d.json()["lines"][0]["unit_price"] == "700.00"
    assert corp_draft(corp).json()["lines"][0]["unit_price"] == "500.00"


def test_rule24_the_invoice_stores_company_and_card_and_shows_them_on_the_receipt(corp):
    inv = issued(corp | {"patient": corp["cpatient"]})
    assert inv["payer_type"] == "corporate" and inv["company"]["name"] == "شركة النيل"
    assert inv["medical_card_number"] == CARD
    # A receipt prints a payment; the payer block is checked on the paper it prints.
    assert pay(corp, inv["id"], 10_000).status_code == 201
    receipt = corp["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/").json()
    assert receipt["payer"] == {"company": "شركة النيل", "medical_card_number": CARD}


def test_rule24_a_cash_invoice_has_no_payer_block(corp):
    inv = issued(corp)
    assert inv["payer_type"] == "cash" and inv["company"] is None
    assert pay(corp, inv["id"], 10_000).status_code == 201
    assert (
        corp["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/receipt/").json()["payer"] is None
    )


def test_rule24_issued_invoice_does_not_move_when_the_payer_or_list_changes(corp):
    inv = issued(corp | {"patient": corp["cpatient"]})
    company_price(corp, corp["nile"], "FILL", 99_000, on=date.today())  # list changes later
    r = corp["c"]["reception"].patch(
        f"/api/v1/patients/{corp['cpatient']}/",
        {"payer_type": "cash", "payer_change_reason": "الشركة انتهى التعاقد"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    again = corp["c"]["reception"].get(f"/api/v1/invoices/{inv['id']}/").json()
    assert again["company"]["name"] == "شركة النيل" and again["medical_card_number"] == CARD
    assert again["lines"][0]["unit_price"] == "500.00" and again["total"] == inv["total"]


def test_rule25_a_procedure_missing_from_the_company_list_is_refused_not_cash_priced(corp):
    r = corp_draft(corp, lines=[line(corp, "RCT")])
    assert r.status_code == 409 and code_of(r) == "no_company_price"
    msg = r.json()["error"]["message"]
    assert "شركة النيل" in msg and "إجراء RCT" in msg
    # and nothing was written
    from apps.billing.models import Invoice

    assert not Invoice.objects.filter(patient_id=corp["cpatient"]).exists()


def test_rule25_a_company_with_no_list_at_all_cannot_be_invoiced(corp):
    bare = add_company("شركة بلا قائمة")
    pid = register(corp, bare, card="BR-00000001").json()["id"]
    r = draft(corp | {"patient": pid})
    assert code_of(r) == "no_company_price"


def test_rule25_catalogue_shows_company_prices_and_null_for_unlisted(corp):
    q = f"?branch={corp['branch'].pk}&doctor={corp['doctor'].pk}&patient={corp['cpatient']}"
    rows = {
        r["code"]: r["unit_price"]
        for r in corp["c"]["reception"].get("/api/v1/billing/procedures/" + q).json()
    }
    assert rows["FILL"] == "500.00" and rows["RCT"] is None


def test_rule26_corporate_registration_needs_company_and_a_valid_card(world):
    nile = add_company()
    base = {"payer_type": "corporate"}
    c = world["c"]["reception"]

    def post(**extra):
        return c.post(
            "/api/v1/patients/", payload(phone_raw=next(_phones), **base, **extra), format="json"
        )

    assert post(medical_card_number=CARD).status_code == 400  # no company
    assert post(company=nile.pk).status_code == 400  # no card
    assert post(company=nile.pk, medical_card_number="12").status_code == 400  # too short
    assert post(company=nile.pk, medical_card_number="١٢٣٤٥٦").status_code == 400  # Arabic digits
    ok = post(company=nile.pk, medical_card_number=" nc 2026 0042 ")
    assert ok.status_code == 201 and ok.json()["medical_card_number"] == "NC20260042"
    assert ok.json()["company"]["name"] == "شركة النيل"


def test_rule26_cash_patients_carry_no_company_or_card(world):
    nile = add_company()
    bad = world["c"]["reception"].post(
        "/api/v1/patients/", payload(company=nile.pk, medical_card_number=CARD), format="json"
    )
    assert bad.status_code == 400


def test_rule26_a_card_number_is_unique_per_company_not_across_companies(world):
    a, b = add_company("أ"), add_company("ب")
    assert register(world, a).status_code == 201
    r = world["c"]["reception"].post(
        "/api/v1/patients/",
        payload(
            full_name="سمير خالد عمر",
            phone_raw=next(_phones),
            payer_type="corporate",
            company=a.pk,
            medical_card_number=CARD,
        ),
        format="json",
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "duplicate_card"
    ok = world["c"]["reception"].post(
        "/api/v1/patients/",
        payload(
            full_name="سمير خالد عمر",
            phone_raw=next(_phones),
            payer_type="corporate",
            company=b.pk,
            medical_card_number=CARD,
        ),
        format="json",
    )
    assert ok.status_code == 201


def test_rule26_inactive_company_cannot_be_assigned(world):
    off = add_company("متوقفة", is_active=False)
    assert register(world, off).status_code == 400


def test_rule26_changing_payer_needs_a_reason_and_is_audited(corp):
    c, pid = corp["c"]["reception"], corp["cpatient"]
    no_reason = c.patch(f"/api/v1/patients/{pid}/", {"payer_type": "cash"}, format="json")
    assert no_reason.status_code == 400 and code_of(no_reason) == "payer_reason_required"
    ok = c.patch(
        f"/api/v1/patients/{pid}/",
        {"payer_type": "cash", "payer_change_reason": "ترك الشركة"},
        format="json",
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["payer_type"] == "cash" and body["company"] is None
    assert body["medical_card_number"] == ""
    row = AuditLog.objects.filter(object_type="patient", object_id=str(pid)).latest("id")
    assert row.reason == "ترك الشركة" and row.before["payer_type"] == "corporate"


def test_rule26_payer_cannot_change_while_a_draft_is_open(corp):
    assert corp_draft(corp).status_code == 201
    r = corp["c"]["reception"].patch(
        f"/api/v1/patients/{corp['cpatient']}/",
        {"payer_type": "cash", "payer_change_reason": "ترك الشركة"},
        format="json",
    )
    assert r.status_code == 409 and code_of(r) == "payer_change_with_draft"


def test_rule26_editing_other_fields_does_not_need_a_reason_even_if_the_contract_ended(corp):
    Company.objects.filter(pk=corp["nile"].pk).update(contract_end=date.today() - timedelta(days=1))
    r = corp["c"]["reception"].patch(
        f"/api/v1/patients/{corp['cpatient']}/", {"address": "الإسكندرية"}, format="json"
    )
    assert r.status_code == 200


def test_rule26_a_draft_is_refused_when_the_company_is_inactive_or_out_of_contract(corp):
    Company.objects.filter(pk=corp["nile"].pk).update(contract_end=date.today() - timedelta(days=1))
    r = corp_draft(corp)
    assert r.status_code == 409 and code_of(r) == "company_contract_ended"
    Company.objects.filter(pk=corp["nile"].pk).update(contract_end=None, is_active=False)
    assert code_of(corp_draft(corp)) == "company_inactive"
