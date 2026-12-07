"""MONEY-RULES 23 (companies and their price lists) and 26 (permissions, audit)."""

from __future__ import annotations

import pytest

from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import Company


@pytest.fixture
def clients(make_user):
    return {
        "owner": logged_in_client(make_user("owner", [])),
        "manager": logged_in_client(make_user("branch_manager", ["MI"])),
        "reception": logged_in_client(make_user("reception", ["MI"])),
        "accountant": logged_in_client(make_user("accountant", ["MI"])),
        "auditor": logged_in_client(make_user("insurance_auditor", ["MI"])),
        "doctor": logged_in_client(make_user("doctor", ["MI"])),
    }


def new_company(client, name="شركة النيل للتأمين", **extra):
    return client.post(
        "/api/v1/companies/",
        {"name": name, "contact": "٠١٢٣ مدير الحسابات", "payer_kind": "corporate", **extra},
        format="json",
    )


@pytest.mark.parametrize("who", ["owner", "manager"])
def test_rule23_owner_and_manager_create_and_edit_companies(clients, who):
    r = new_company(clients[who])
    assert r.status_code == 201, r.json()
    cid = r.json()["id"]
    r = clients[who].patch(
        f"/api/v1/companies/{cid}/",
        {"contract_start": "2026-01-01", "contract_end": "2026-12-31"},
        format="json",
    )
    assert r.status_code == 200 and r.json()["contract_end"] == "2026-12-31"


def test_a_company_is_not_created_without_saying_who_the_payer_is(clients):
    """No default payer_kind (reviewer, 7 Dec): an insurance company and a corporate with a
    transfer letter are different payers, and guessing labels the company wrongly for good."""
    r = clients["owner"].post("/api/v1/companies/", {"name": "شركة بلا نوع"}, format="json")
    assert r.status_code == 400, r.json()
    assert not Company.objects.filter(name="شركة بلا نوع").exists()


@pytest.mark.parametrize("who", ["reception", "accountant", "auditor", "doctor"])
def test_rule26_other_roles_cannot_write_companies(clients, who):
    assert new_company(clients[who]).status_code == 403


def test_rule26_reception_picks_active_companies_by_name_only(clients):
    new_company(clients["owner"], name="شركة أ")
    off = new_company(clients["owner"], name="شركة ب").json()["id"]
    clients["owner"].patch(f"/api/v1/companies/{off}/", {"is_active": False}, format="json")
    rows = clients["reception"].get("/api/v1/companies/").json()
    assert [r["name"] for r in rows] == ["شركة أ"]
    # No contact, no contract terms; the kind is not contract data and the patient form needs it
    # to know whether the card carries a percent at all (MONEY-RULES 33).
    assert set(rows[0]) == {"id", "name", "is_active", "kind"}
    assert clients["reception"].get(f"/api/v1/companies/{off}/").status_code == 403


@pytest.mark.parametrize("who", ["accountant", "auditor", "manager", "owner"])
def test_rule26_read_roles_see_every_company_with_terms(clients, who):
    new_company(clients["owner"], name="شركة أ")
    off = new_company(clients["owner"], name="شركة ب").json()["id"]
    clients["owner"].patch(f"/api/v1/companies/{off}/", {"is_active": False}, format="json")
    rows = clients[who].get("/api/v1/companies/").json()
    assert len(rows) == 2 and "contact" in rows[0]


def test_rule26_doctor_sees_no_companies(clients):
    assert clients["doctor"].get("/api/v1/companies/").status_code == 403


def test_company_names_are_unique_ignoring_case_and_dates_must_be_ordered(clients):
    assert new_company(clients["owner"], name="Nile Care").status_code == 201
    dup = new_company(clients["owner"], name="nile care")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_company"
    bad = new_company(
        clients["owner"], name="Other", contract_start="2026-05-01", contract_end="2026-04-01"
    )
    assert bad.status_code == 400


def test_rule26_company_changes_are_audited(clients):
    cid = new_company(clients["owner"]).json()["id"]
    clients["manager"].patch(f"/api/v1/companies/{cid}/", {"is_active": False}, format="json")
    rows = list(AuditLog.objects.filter(object_type="company", object_id=str(cid)))
    assert [r.action for r in rows] == ["create", "update"]
    assert rows[1].before == {"is_active": True} and rows[1].after == {"is_active": False}


def test_rule23_owner_and_manager_add_company_prices(clients, make_user):
    from datetime import date

    from apps.billing.models import DoctorGrade, Procedure
    from apps.core.models import Branch

    DoctorGrade.objects.get_or_create(code="specialist", defaults={"name_ar": "أخصائي"})
    proc = Procedure.objects.create(code="FILL", name_ar="حشو", category="عام")
    cid = new_company(clients["owner"]).json()["id"]
    body = {
        "procedure": proc.pk,
        "branch": Branch.objects.get(code="MI").pk,
        "grade": "specialist",
        "amount": "500.00",
        "effective_from": date(2026, 1, 1).isoformat(),
    }
    for who in ("reception", "accountant", "auditor", "doctor"):
        assert (
            clients[who].post(f"/api/v1/companies/{cid}/prices/", body, format="json").status_code
            == 403
        )
    # A manager adds prices for their own branch only; the cash list is still owner-only (rule 21).
    mine = clients["manager"].post(f"/api/v1/companies/{cid}/prices/", body, format="json")
    assert mine.status_code == 201
    other = {**body, "branch": Branch.objects.exclude(code="MI").first().pk}
    assert (
        clients["manager"]
        .post(f"/api/v1/companies/{cid}/prices/", other, format="json")
        .status_code
        == 404
    )
    assert clients["manager"].post("/api/v1/billing/prices/", body, format="json").status_code in (
        403,
        404,
        405,
    )
    body = {**body, "amount": "510.00", "effective_from": date(2026, 2, 1).isoformat()}
    ok = clients["owner"].post(f"/api/v1/companies/{cid}/prices/", body, format="json")
    assert ok.status_code == 201
    dup = clients["owner"].post(f"/api/v1/companies/{cid}/prices/", body, format="json")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "price_exists"
    rows = clients["accountant"].get(f"/api/v1/companies/{cid}/prices/").json()
    assert {r["amount"] for r in rows} == {"500.00", "510.00"} and rows[0]["grade"] == "specialist"


def test_a_percent_company_is_created_and_read_through_the_api(clients):
    """Youssef, voice 58900725: a company is exactly one kind, and the kind is explicit."""
    r = new_company(clients["owner"], name="أكسا", kind="percent", share_percent="20.00")
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["kind"] == "percent" and body["share_percent"] == "20.00"
    read = clients["accountant"].get(f"/api/v1/companies/{body['id']}/")
    assert read.json()["kind"] == "percent" and read.json()["share_percent"] == "20.00"


def test_a_percent_company_needs_its_percent_and_a_price_list_one_keeps_none(clients):
    missing = new_company(clients["owner"], name="بلا نسبة", kind="percent")
    assert missing.status_code == 400
    listed = new_company(clients["owner"], name="قائمة", kind="price_list", share_percent="20.00")
    assert listed.status_code == 201, listed.json()
    assert listed.json()["share_percent"] is None


def test_switching_a_company_to_percent_is_refused_while_it_has_prices(clients):
    from datetime import date

    from apps.billing.models import DoctorGrade, Procedure, ProcedurePrice
    from apps.core.models import Branch

    branch = Branch.objects.get(code="MI")
    grade, _ = DoctorGrade.objects.get_or_create(
        code="specialist", defaults={"name_ar": "أخصائي", "sort": 0}
    )
    procedure = Procedure.objects.create(code="CHK", name_ar="كشف", category="كشف")
    company_id = new_company(clients["owner"], name="قائمة أسعار").json()["id"]
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=branch,
        grade=grade,
        company_id=company_id,
        amount_pt=10_000,
        effective_from=date(2026, 1, 1),
    )
    refused = clients["owner"].patch(
        f"/api/v1/companies/{company_id}/",
        {"kind": "percent", "share_percent": "20.00"},
        format="json",
    )
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "company_has_prices"


def test_a_center_company_row_reads_as_a_center_row_not_a_500(clients, make_user):
    """MONEY-RULES 23: a company list falls back to its center row like the cash list does."""
    from datetime import date

    from apps.billing.models import DoctorGrade, Procedure
    from apps.billing.services import pricing

    DoctorGrade.objects.get_or_create(code="specialist", defaults={"name_ar": "أخصائي"})
    proc = Procedure.objects.create(code="FILL", name_ar="حشو", category="عام")
    cid = new_company(clients["owner"]).json()["id"]
    owner = make_user("owner", [])
    pricing.add_price(
        user=owner,
        procedure_id=proc.pk,
        branch_id=None,
        grade_code="specialist",
        amount_pt=50_000,
        effective_from=date(2026, 1, 1),
        company_id=cid,
    )
    rows = clients["accountant"].get(f"/api/v1/companies/{cid}/prices/")
    assert rows.status_code == 200, rows.content[:200]
    body = rows.json()
    assert len(body) == 1
    assert body[0]["branch"] is None and body[0]["source"] == "center"
    assert body[0]["amount"] == "500.00"
