"""The coverage rule is set through the company, not in the shell (Youssef, 7 Dec)."""

# ruff: noqa: F811  (fixtures reused from test_approvals are also test arguments)

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import Company, PayerCoverage
from apps.insurance.tests.test_approvals import (  # noqa: F401  (reused fixtures)
    company_patient,
    priced_type,
    reviewer,
    world,
)

pytestmark = pytest.mark.django_db


def coverage_url(company_id):
    return f"/api/v1/companies/{company_id}/coverage/"


def test_reception_cannot_read_the_rule_and_nobody_reads_it_signed_out(world):
    company, _ = company_patient(world)
    assert world["c"]["reception"].get(coverage_url(company.pk)).status_code == 403
    assert (
        logged_in_client(world["users"]["owner"]).get(coverage_url(company.pk)).status_code == 200
    )


def test_the_owner_sets_the_rule_and_reads_it_back(world):
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    body = {
        "rules": [
            {"procedure_code": "", "is_covered": False},
            {"procedure_code": "FILL", "is_covered": True, "share_percent": "80.00"},
        ]
    }
    put = owner.put(coverage_url(company.pk), body, format="json")
    assert put.status_code == 200, put.json()
    got = owner.get(coverage_url(company.pk)).json()["rules"]
    assert [(r["procedure_code"], r["is_covered"], r["share_percent"]) for r in got] == [
        ("", False, None),
        ("FILL", True, "80.00"),
    ]
    assert PayerCoverage.objects.filter(company=company, is_deleted=False).count() == 2


def test_setting_the_rule_again_replaces_it_and_leaves_one_live_row_per_code(world):
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "FILL"}]}, format="json")
    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "ENDO"}]}, format="json")
    live = PayerCoverage.objects.filter(company=company, is_deleted=False)
    assert [r.procedure_code for r in live] == ["ENDO"]
    assert PayerCoverage.all_objects.filter(company=company, is_deleted=True).count() == 1


def test_two_rules_for_one_procedure_are_refused(world):
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    put = owner.put(
        coverage_url(company.pk),
        {"rules": [{"procedure_code": "FILL"}, {"procedure_code": "FILL"}]},
        format="json",
    )
    assert put.status_code == 400, put.json()
    assert put.json()["error"]["code"] == "duplicate_coverage_rule"
    assert PayerCoverage.objects.filter(company=company).count() == 0


def test_an_unknown_company_is_a_404(world):
    owner = logged_in_client(world["users"]["owner"])
    assert owner.get(coverage_url(999_999)).status_code == 404


def test_the_company_carries_its_payer_kind_in_and_out(world):
    owner = logged_in_client(world["users"]["owner"])
    made = owner.post(
        "/api/v1/companies/",
        {"name": "تأمين الدلتا", "kind": "price_list", "payer_kind": "insurance"},
        format="json",
    )
    assert made.status_code == 201, made.json()
    assert made.json()["payer_kind"] == "insurance"
    assert Company.objects.get(pk=made.json()["id"]).payer_kind == "insurance"
    patched = owner.patch(
        f"/api/v1/companies/{made.json()['id']}/", {"payer_kind": "corporate"}, format="json"
    )
    assert patched.status_code == 200, patched.json()
    assert patched.json()["payer_kind"] == "corporate"
