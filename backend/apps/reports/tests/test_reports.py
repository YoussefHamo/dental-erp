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
        "bridge",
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


def test_the_bridge_adds_up_and_names_the_advance_separately(world):
    """What the period's invoices bill is what was paid on them, plus the advances used on them,
    plus what is still owed - with an advance in the mix, not only payments."""

    from django.utils import timezone

    from apps.billing.models import Advance, AdvanceUse, PaymentMethod
    from apps.billing.tests.helpers import issued, line, open_shift, pay

    shift = open_shift(world)
    invoice = issued(world, lines=[line(world, "FILL"), line(world, "RCT")])  # 850.00 + 1,600.00
    assert pay(world, invoice["id"], 50_000).status_code < 300
    deposit = Advance.objects.create(
        patient_id=world["patient"],
        branch=world["branch"],
        shift_id=shift["id"],
        method=PaymentMethod.CASH,
        amount_pt=100_000,
        received_at=timezone.now(),
    )
    AdvanceUse.objects.create(
        advance=deposit,
        invoice_id=invoice["id"],
        amount_pt=100_000,
        used_at=timezone.now(),
    )

    body = world["c"]["owner"].get("/api/v1/reports/", _period()).json()
    bridge = body["bridge"]

    def pt(text: str) -> int:
        return round(float(text.replace(",", "")) * 100)

    assert pt(bridge["invoiced"]) == 245_000
    assert pt(bridge["paid"]) == 50_000
    assert pt(bridge["advance"]) == 100_000
    assert pt(bridge["outstanding"]) == 95_000
    # The identity the reader is meant to be able to do in their head.
    assert pt(bridge["paid"]) + pt(bridge["advance"]) + pt(bridge["outstanding"]) == pt(
        bridge["invoiced"]
    )
    # Both lines came from invoicing directly, so no completed procedure stands behind either.
    assert pt(bridge["backed"]) == 0
    assert pt(bridge["unbacked"]) == pt(bridge["invoiced"])
