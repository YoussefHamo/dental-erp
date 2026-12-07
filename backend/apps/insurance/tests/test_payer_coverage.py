"""The payer's coverage rule (Youssef, 7 Dec): which procedures it carries, and the prefill."""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.insurance.models import Company, CompanyKind, PayerCoverage, PayerKind
from apps.insurance.services.coverage import covers, prefill_share_bp

pytestmark = pytest.mark.django_db


def a_payer(**over):
    fields = {"name": "شركة النيل للتأمين", "kind": CompanyKind.PRICE_LIST}
    fields.update(over)
    return Company.objects.create(**fields)


def test_a_payer_is_corporate_until_someone_says_insurance():
    """Every payer that existed before this field was contracted the same way."""
    assert a_payer().payer_kind == PayerKind.CORPORATE
    assert a_payer(name="تأمين مصر", payer_kind=PayerKind.INSURANCE).payer_kind == "insurance"


def test_a_payer_with_no_rule_covers_everything():
    """No rule is not an exclusion: the clinic does not invent one."""
    assert covers(a_payer(), "FILL") is True


def test_a_blanket_row_decides_every_code():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="", is_covered=False)
    assert covers(payer, "FILL") is False
    assert covers(payer, "ENDO") is False


def test_a_code_row_overrides_the_blanket_row():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="", is_covered=False)
    PayerCoverage.objects.create(company=payer, procedure_code="FILL", is_covered=True)
    assert covers(payer, "FILL") is True
    assert covers(payer, "ENDO") is False


def test_listed_codes_only_means_the_unlisted_ones_are_out():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="FILL")
    assert covers(payer, "FILL") is True
    assert covers(payer, "ENDO") is False


def test_the_share_is_a_prefill_and_never_a_second_rule():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="", share_percent_bp=8000)
    assert prefill_share_bp(payer, "FILL") == 8000
    PayerCoverage.objects.create(company=payer, procedure_code="FILL", share_percent_bp=5000)
    assert prefill_share_bp(payer, "FILL") == 5000
    assert prefill_share_bp(payer, "ENDO") == 8000
    assert prefill_share_bp(a_payer(name="بلا قاعدة"), "FILL") is None


def test_one_live_row_per_code():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="FILL")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            PayerCoverage.objects.create(company=payer, procedure_code="FILL")


def test_a_payer_with_no_rule_at_all_covers_every_code():
    """The default is covering: a payer that states no rule excludes nothing (reviewer, 7 Dec)."""
    payer = a_payer(name="بلا قاعدة")
    assert covers(payer, "FILL") is True
    assert covers(payer, "ENDO") is True


def test_a_covering_blanket_covers_the_codes_it_does_not_name_and_an_exclusion_still_wins():
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="", is_covered=True)
    PayerCoverage.objects.create(company=payer, procedure_code="ENDO", is_covered=False)
    assert covers(payer, "FILL") is True  # nothing names FILL: the blanket row decides it
    assert covers(payer, "ENDO") is False  # the code row overrides the blanket row


def test_the_lookup_normalises_the_code_it_is_asked_about():
    """A caller that asks about `fill` must find the stored FILL, not the blanket row - which is
    the opposite answer when the blanket row is the one that excludes (reviewer, 7 Dec)."""
    payer = a_payer()
    PayerCoverage.objects.create(company=payer, procedure_code="", is_covered=False)
    PayerCoverage.objects.create(
        company=payer, procedure_code="FILL", is_covered=True, share_percent_bp=7000
    )
    assert covers(payer, "fill") is True
    assert covers(payer, " FILL ") is True
    assert prefill_share_bp(payer, "fill") == 7000
    assert covers(payer, "RCT") is False
