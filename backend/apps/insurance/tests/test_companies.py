"""MONEY-RULES 23 (companies and their price lists) and 26 (permissions, audit)."""

from __future__ import annotations

import pytest

from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client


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
        {"name": name, "contact": "٠١٢٣ مدير الحسابات", **extra},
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


@pytest.mark.parametrize("who", ["reception", "accountant", "auditor", "doctor"])
def test_rule26_other_roles_cannot_write_companies(clients, who):
    assert new_company(clients[who]).status_code == 403


def test_rule26_reception_picks_active_companies_by_name_only(clients):
    new_company(clients["owner"], name="شركة أ")
    off = new_company(clients["owner"], name="شركة ب").json()["id"]
    clients["owner"].patch(f"/api/v1/companies/{off}/", {"is_active": False}, format="json")
    rows = clients["reception"].get("/api/v1/companies/").json()
    assert [r["name"] for r in rows] == ["شركة أ"]
    assert set(rows[0]) == {"id", "name", "is_active"}  # no contact, no contract terms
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
    page = clients["accountant"].get(f"/api/v1/companies/{cid}/prices/").json()
    assert page["count"] == 2 and page["limit"] == 500 and page["offset"] == 0
    rows = page["results"]
    assert {r["amount"] for r in rows} == {"500.00", "510.00"} and rows[0]["grade"] == "specialist"


def test_rule23_company_price_must_be_more_than_zero_and_list_is_paged(clients):
    from datetime import date

    from apps.billing.models import DoctorGrade, Procedure
    from apps.core.models import Branch

    DoctorGrade.objects.get_or_create(code="specialist", defaults={"name_ar": "أخصائي"})
    proc = Procedure.objects.create(code="FILL2", name_ar="حشو 2", category="عام")
    cid = new_company(clients["owner"], name="شركة صفر").json()["id"]
    url = f"/api/v1/companies/{cid}/prices/"
    body = {
        "procedure": proc.pk,
        "branch": Branch.objects.get(code="MI").pk,
        "grade": "specialist",
        "amount": "0.00",
        "effective_from": date(2026, 1, 1).isoformat(),
    }
    zero = clients["owner"].post(url, body, format="json")
    assert zero.status_code == 400 and "amount" in zero.json()["error"]["field_errors"]
    for day in (1, 2, 3):
        ok = {**body, "amount": "10.00", "effective_from": date(2026, 3, day).isoformat()}
        assert clients["owner"].post(url, ok, format="json").status_code == 201
    page = clients["owner"].get(url + "?limit=2&offset=1").json()
    assert page["count"] == 3 and page["limit"] == 2 and len(page["results"]) == 2
    assert clients["owner"].get(url + "?limit=abc").status_code == 400
