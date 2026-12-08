"""Company reads. Companies belong to the centre, not a branch, so there is no branch scoping."""

from __future__ import annotations

from datetime import date

from django.db.models import Q, QuerySet

from apps.core.selectors import for_user
from apps.insurance.models import ApprovalRequest, Company


def companies(*, active_only: bool = False) -> QuerySet[Company]:
    qs = Company.objects.all()
    return qs.filter(is_active=True) if active_only else qs


def company_by_id(pk: int) -> Company | None:
    return Company.objects.filter(pk=pk).first()


def in_contract(company: Company, on: date) -> bool:
    return (company.contract_start is None or company.contract_start <= on) and (
        company.contract_end is None or on <= company.contract_end
    )


def approvals_for_user(user, *, patient_id=None, status=None) -> QuerySet[ApprovalRequest]:
    """The requests the user may see: their branches only (an auditor included)."""
    rows = (
        for_user(
            ApprovalRequest.objects.select_related(
                "company", "decided_by", "entry", "entry__procedure_type", "patient"
            ),
            user,
            branch_field="entry__branch",
        )
        .filter(is_deleted=False)
        # A reversed procedure's approval is history: the un-complete stamped it and the report
        # leaves it out - except one reversed after its line had already gone to the company, which
        # stays, flagged, so the paper shows what the chart did (Youssef, 7 Dec).
        .filter(Q(reversed_at__isnull=True) | Q(reversed_after_sent=True))
        .order_by("-sent_at", "-pk")
    )
    if patient_id:
        rows = rows.filter(patient_id=patient_id)
    if status:
        rows = rows.filter(status=status)
    return rows


def approval_for_user(user, pk: int) -> ApprovalRequest | None:
    """One request the user may answer. A reversed row is never answerable, even the one the report
    keeps because its line had already gone to the company: answering it would re-price a procedure
    that is no longer completed (reviewer, 7 Dec)."""
    return approvals_for_user(user).filter(pk=pk, reversed_at__isnull=True).first()


def entry_for_user(user, pk: int):
    """A chart entry the user may touch: another branch answers 404, not 403."""
    from apps.chart.models import ToothEntry

    return for_user(
        ToothEntry.objects.select_related("patient", "branch").filter(pk=pk, is_deleted=False),
        user,
    ).first()


def claim_batches(*, company_id: int | None = None) -> QuerySet:
    """Every company's batches, newest month first, with how many procedures each carries."""
    from django.db.models import Count

    from apps.insurance.models import ClaimBatch

    rows = (
        ClaimBatch.objects.filter(is_deleted=False)
        .select_related("company")
        # The batch's shortfall is summed from its own lines, so the list reads them in one query
        # for the page rather than one per row.
        .prefetch_related("lines")
        .annotate(line_count=Count("lines"))
        .order_by("-month", "-pk")
    )
    if company_id:
        rows = rows.filter(company_id=company_id)
    return rows


def claim_batch_by_id(pk: int):
    from apps.insurance.models import ClaimBatch

    return (
        ClaimBatch.objects.filter(pk=pk, is_deleted=False)
        .select_related("company")
        .prefetch_related("lines__entry__patient", "lines__entry__procedure_type")
        .first()
    )
