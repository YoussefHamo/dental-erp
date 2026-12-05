"""The reports screen: its own right, its own period, and figures from the rows that own them."""

from __future__ import annotations

from datetime import date

from apps.chart.models import ProcedureStatus, ToothEntry
from apps.reports import selectors


def _period():
    return {"start": "2026-01-01", "end": "2026-12-31"}


def test_a_doctor_and_reception_cannot_read_reports(world, doctor_client):
    assert doctor_client.get("/api/v1/reports/", _period()).status_code == 403
    assert world["c"]["reception"].get("/api/v1/reports/", _period()).status_code == 403


def test_the_owner_gets_every_block(world):
    body = world["c"]["owner"].get("/api/v1/reports/", _period()).json()
    assert set(body) == {
        "start",
        "end",
        "scope",
        "money",
        "by_branch",
        "by_doctor",
        "by_procedure",
        "receivables",
        "attendance",
    }
    assert body["start"] == "2026-01-01" and body["end"] == "2026-12-31"
    assert body["receivables"] is not None
    assert body["attendance"]["no_show_bp"] is None  # no visits yet: no rate, not a zero


def test_a_manager_sees_their_own_branches_and_not_the_companys_money(world):
    body = world["c"]["manager"].get("/api/v1/reports/", _period()).json()
    assert [row["code"] for row in body["by_branch"]] == ["MI"]
    # Contracted revenue is the claims module's, which a manager may not read.
    assert body["receivables"] is None


def test_the_accountant_sees_receivables(world):
    body = world["c"]["accountant"].get("/api/v1/reports/", _period()).json()
    assert body["receivables"] is not None


def test_a_period_that_starts_after_it_ends_is_refused(world):
    bad = world["c"]["owner"].get("/api/v1/reports/", {"start": "2026-03-02", "end": "2026-03-01"})
    assert bad.status_code == 400


def test_revenue_is_the_completed_procedures_own_frozen_money(world):
    """The branch total is the sum of the entries' own frozen figures, not a second formula."""
    owner = world["users"]["owner"]
    rows = selectors.revenue_by_branch(owner, date(2026, 1, 1), date(2026, 12, 31))
    completed = ToothEntry.objects.filter(
        status=ProcedureStatus.COMPLETED, is_deleted=False, priced_at__isnull=False
    )
    assert sum(r["gross_pt"] for r in rows) == sum(e.gross_pt or 0 for e in completed)
    assert sum(r["procedures"] for r in rows) == completed.count()
