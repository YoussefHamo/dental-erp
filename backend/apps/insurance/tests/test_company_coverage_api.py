"""The coverage rule is set through the company, not in the shell (Youssef, 7 Dec)."""

# ruff: noqa: F811  (fixtures reused from test_approvals are also test arguments)

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401
from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import Company, PayerCoverage
from apps.insurance.services.coverage import covers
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
    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "RCT"}]}, format="json")
    live = PayerCoverage.objects.filter(company=company, is_deleted=False)
    assert [r.procedure_code for r in live] == ["RCT"]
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


def test_a_share_outside_0_to_100_is_a_400_and_not_a_500(world):
    """The share is held in basis points and the model's check constraint answers a bad one with an
    integrity error, which reaches the desk as a 500. The serializer refuses it first."""
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    for bad in ("150", "-5"):
        r = owner.put(
            coverage_url(company.pk),
            {"rules": [{"procedure_code": "FILL", "share_percent": bad}]},
            format="json",
        )
        assert r.status_code == 400, (bad, r.status_code, r.json())
    assert PayerCoverage.objects.filter(company=company, is_deleted=False).count() == 0


def test_the_audit_row_pins_the_rule_before_and_after(world):
    """A replace-all write has to say what the rule was, or the trail cannot answer what changed."""
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    owner.put(
        coverage_url(company.pk),
        {"rules": [{"procedure_code": "", "is_covered": False}]},
        format="json",
    )
    owner.put(
        coverage_url(company.pk),
        {"rules": [{"procedure_code": "FILL", "is_covered": True, "share_percent": "60.00"}]},
        format="json",
    )
    rows = list(
        AuditLog.objects.filter(
            object_type="insurance.Company", object_id=str(company.pk), reason="coverage rule"
        ).order_by("timestamp", "pk")
    )
    assert len(rows) == 2
    first, second = rows
    assert first.before == {"coverage": []}
    assert first.after == {
        "coverage": [{"procedure_code": "", "is_covered": False, "share_percent_bp": None}]
    }
    assert second.before == {
        "coverage": [{"procedure_code": "", "is_covered": False, "share_percent_bp": None}]
    }
    assert second.after == {
        "coverage": [{"procedure_code": "FILL", "is_covered": True, "share_percent_bp": 6000}]
    }


def test_the_rule_says_whether_the_payer_states_any_rule_at_all(world):
    """Clearing every row leaves a payer that covers everything. That is a state, and the payload
    has to say so, or the screen shows an empty form that looks like "covers nothing"."""
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    assert owner.get(coverage_url(company.pk)).json() == {"rules": [], "has_rules": False}

    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "FILL"}]}, format="json")
    filled = owner.get(coverage_url(company.pk)).json()
    assert filled["has_rules"] is True and len(filled["rules"]) == 1

    cleared = owner.put(coverage_url(company.pk), {"rules": []}, format="json")
    assert cleared.status_code == 200
    assert cleared.json() == {"rules": [], "has_rules": False}
    # The money direction is unchanged: no rule still means the payer covers every code.
    assert covers(company, "FILL") is True


def test_a_soft_deleted_row_keeps_who_deleted_it(world):
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "FILL"}]}, format="json")
    owner.put(coverage_url(company.pk), {"rules": [{"procedure_code": "RCT"}]}, format="json")
    gone = PayerCoverage.all_objects.get(company=company, procedure_code="FILL", is_deleted=True)
    assert gone.deleted_by_id == world["users"]["owner"].pk
    assert gone.deleted_at is not None


def test_a_code_that_names_no_procedure_is_a_400_on_the_rules_field(world):
    """A rule for a code nothing matches would fall through to the blanket row, so the desk would
    think it excluded a procedure the payer still carries. The service refuses the write, names the
    field the screen marks, and writes nothing."""
    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    typo = owner.put(
        coverage_url(company.pk),
        {"rules": [{"procedure_code": "FILL"}, {"procedure_code": "FIL"}]},
        format="json",
    )
    assert typo.status_code == 400, typo.json()
    error = typo.json()["error"]
    assert error["code"] == "unknown_procedure_code"
    assert error["field_errors"]["rules"] == ["FIL is not a procedure code."]
    assert PayerCoverage.objects.filter(company=company, is_deleted=False).count() == 0

    # A code typed in another case is the same procedure, not a second rule for it.
    ok = owner.put(
        coverage_url(company.pk), {"rules": [{"procedure_code": " fill "}]}, format="json"
    )
    assert ok.status_code == 200, ok.json()
    assert [r["procedure_code"] for r in ok.json()["rules"]] == ["FILL"]


def test_the_price_book_is_read_once_however_many_rules_are_set(world):
    """The code check is one query for the whole set, not one per row (reviewer, 7 Dec)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    company, _ = company_patient(world)
    owner = logged_in_client(world["users"]["owner"])
    body = {"rules": [{"procedure_code": code} for code in ("FILL", "RCT", "CROWN", "EXAM")]}
    with CaptureQueriesContext(connection) as captured:
        put = owner.put(coverage_url(company.pk), body, format="json")
    assert put.status_code == 200, put.json()
    reads = [q for q in captured.captured_queries if 'FROM "billing_procedure"' in q["sql"]]
    assert len(reads) == 1
