"""Company reads. Companies belong to the centre, not a branch, so there is no branch scoping."""

from __future__ import annotations

from datetime import date

from django.db.models import QuerySet

from apps.insurance.models import Company


def companies(*, active_only: bool = False) -> QuerySet[Company]:
    qs = Company.objects.all()
    return qs.filter(is_active=True) if active_only else qs


def company_by_id(pk: int) -> Company | None:
    return Company.objects.filter(pk=pk).first()


def in_contract(company: Company, on: date) -> bool:
    return (company.contract_start is None or company.contract_start <= on) and (
        company.contract_end is None or on <= company.contract_end
    )
