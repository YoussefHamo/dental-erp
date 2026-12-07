"""What a payer covers, procedure by procedure (Youssef, 7 Dec).

The rule lives on the payer: one blanket row, per-code rows that override it, and an optional
share that only pre-fills the insurance amount a reviewer then edits. Nothing here decides an
amount on its own, and nothing here is a percentage the desk can edit.
"""

from __future__ import annotations

from apps.insurance.models import Company, PayerCoverage


def coverage_row(company: Company, procedure_code: str) -> PayerCoverage | None:
    """The row that decides this code: the one naming it, else the blanket row.

    The code is normalised on the way in as well as at the edge, so a caller that asks about
    `fill` finds the stored FILL instead of falling through to the blanket row - which is the
    opposite answer when the blanket row is the one that excludes.
    """
    code = (procedure_code or "").strip().upper()
    rows = {row.procedure_code: row for row in company.coverages.filter(is_deleted=False)}
    return rows.get(code) or rows.get("")


def covers(company: Company, procedure_code: str) -> bool:
    """Whether the payer carries this procedure at all.

    A payer with no rule states no exclusion, so it covers everything; a payer that lists codes
    covers those and nothing else.
    """
    rows = company.coverages.filter(is_deleted=False)
    row = coverage_row(company, procedure_code)
    if row is not None:
        return row.is_covered
    return not rows.exists()


def prefill_share_bp(company: Company, procedure_code: str) -> int | None:
    """The share that pre-fills the reviewer's insurance amount, if the payer states one."""
    row = coverage_row(company, procedure_code)
    return None if row is None else row.share_percent_bp
