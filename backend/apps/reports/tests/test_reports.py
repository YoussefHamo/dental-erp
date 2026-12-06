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


def test_a_branch_scopes_every_block_to_that_branch(world):
    """The screen claimed to be a branch report while reporting the centre (Main, 6 Dec): a branch
    in the query is that branch's report, and the centre is what you get without one."""
    from apps.billing.tests.helpers import issued, line, open_shift, pay

    open_shift(world)
    invoice = issued(world, lines=[line(world, "FILL")])
    assert pay(world, invoice["id"], 50_000).status_code < 300

    centre = world["c"]["owner"].get("/api/v1/reports/", _period()).json()
    mine = world["c"]["owner"].get(
        "/api/v1/reports/", {**_period(), "branch": world["branch"].pk}
    ).json()

    assert centre["scope"]["all_branches"] is True
    assert mine["scope"]["all_branches"] is False
    assert [b["code"] for b in mine["scope"]["branches"]] == ["MI"]
    # One branch's report is the same statement the centre makes about that branch.
    assert [row["code"] for row in mine["by_branch"]] == ["MI"]
    assert mine["by_branch"][0]["gross"] == centre["by_branch"][0]["gross"]
    assert mine["money"]["invoices_issued"] == centre["money"]["invoices_issued"] == 1
    assert mine["money"]["collected"] == centre["money"]["collected"]


def test_a_branch_with_nothing_in_it_reports_zero_rather_than_the_centre(world):
    from apps.core.models import Branch

    empty = Branch.objects.get_or_create(
        code="SM",
        defaults={"center": world["branch"].center, "name_ar": "سموحة", "name_en": "Smouha"},
    )[0]
    body = world["c"]["owner"].get(
        "/api/v1/reports/", {**_period(), "branch": empty.pk}
    ).json()
    assert body["money"]["invoices_issued"] == 0
    assert body["money"]["collected"] == "0.00"
    assert [row["code"] for row in body["by_branch"]] == ["SM"]
    assert body["by_doctor"] == [] and body["by_procedure"] == []


def test_a_branch_that_is_not_yours_is_refused(world):
    from apps.core.models import Branch

    other = Branch.objects.get_or_create(
        code="SM",
        defaults={"center": world["branch"].center, "name_ar": "سموحة", "name_en": "Smouha"},
    )[0]
    assert other not in world["users"]["manager"].branches.all()
    refused = world["c"]["manager"].get("/api/v1/reports/", {**_period(), "branch": other.pk})
    assert refused.status_code == 400
    assert "branch" in refused.json()["error"]["field_errors"]


def test_the_bridge_counts_every_line_even_when_the_amounts_are_equal(world):
    """Three charge lines of the same amount, each with a completed procedure behind it.

    `.distinct().values_list("total_pt")` put SQL DISTINCT on the amount alone, so equal lines
    collapsed into one: on the reviewer's database 252 backed lines, 244 of them the same 15,000 pt,
    reported 2,600 of backed work instead of 46,400 (reviewer, 6 Dec). Dedupe belongs on the line's
    identity, and backed plus unbacked must still be the invoiced total.
    """
    from django.utils import timezone

    from apps.billing.models import Invoice
    from apps.billing.tests.helpers import issued, line, open_shift
    from apps.chart.models import ProcedureStatus, ToothEntry
    from apps.chart.models import ProcedureType

    open_shift(world)
    made = issued(world, lines=[line(world, "FILL"), line(world, "FILL"), line(world, "FILL")])
    invoice = Invoice.objects.get(pk=made["id"])
    kind = ProcedureType.objects.create(
        code="BRIDGEFILL",
        name_ar="حشو",
        color="#123456",
        billing_procedure_id=world["procs"]["FILL"],
    )
    lines = list(invoice.lines.filter(is_deleted=False))
    assert len(lines) == 3 and len({ln.total_pt for ln in lines}) == 1  # the amounts are equal
    for n, invoice_line in enumerate(lines):
        ToothEntry.objects.create(
            patient_id=world["patient"],
            branch=world["branch"],
            dentition="permanent",
            tooth=str(10 + n),
            procedure_type=kind,
            doctor=world["doctor"],
            status=ProcedureStatus.COMPLETED,
            priced_at=timezone.now(),
            invoice_line=invoice_line,
        )

    body = world["c"]["owner"].get("/api/v1/reports/", _period()).json()
    bridge = body["bridge"]

    def pt(text: str) -> int:
        return round(float(text.replace(",", "")) * 100)

    one_line = lines[0].total_pt
    assert pt(bridge["backed"]) == one_line * 3  # not one line's worth
    assert pt(bridge["backed"]) + pt(bridge["unbacked"]) == pt(bridge["invoiced"])
    assert pt(bridge["unbacked"]) == 0
