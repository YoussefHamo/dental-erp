"""Finishing a procedure, taking a completion back, and deleting it from the chart (Youssef, 8 Dec).

Youssef's design: the buttons sit on the row itself. Complete is the clinician's right
(chart.complete). Taking a completion back, and deleting the entry outright, is the money side of
the same act, so it answers to chart.uncomplete as well - held by the branch manager, the company
reviewer and the accountant. A delete is a soft delete: the row leaves the chart and the statement,
and the change log keeps who deleted it, when, why, and what its status and money were.

Every gate here is asserted both ways, and the delete tests are what stop the statement quietly
charging a procedure that no longer exists.
"""

from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import Invoice
from apps.billing.services.invoices import void
from apps.billing.tests.helpers import code_of
from apps.chart.models import ToothEntry
from apps.chart.services import set_entry_status
from apps.chart.tests.test_money import complete, corporate_patient, link
from apps.core.errors import PermissionDeniedForRole
from apps.core.models import AuditLog, Role
from apps.insurance.models import ClaimBatch, ClaimLine, Company, CompanyKind

pytestmark = pytest.mark.django_db


def record(world, ctype, patient_id=None, tooth="16") -> ToothEntry:
    """A planned procedure on the chart, recorded by the doctor (recording is chart.write)."""
    r = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient_id or world['patient']}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": tooth,
            "procedure_type": ctype.pk,
            "status": "planned",
        },
        format="json",
    )
    assert r.status_code == 201, r.content
    return ToothEntry.objects.get(pk=r.json()["id"])


def chart_ids(world, client) -> list[int]:
    r = client.get(f"/api/v1/patients/{world['patient']}/chart/")
    assert r.status_code == 200, r.content
    return [row["id"] for row in r.json()["entries"]]


def test_the_matrix_gives_the_money_side_the_right_and_leaves_completing_alone(world):
    """chart.uncomplete is its own right: the manager, reviewer and accountant hold it."""
    from apps.core import permissions_registry as registry

    # The code matrix first: the row in the database comes from the migration, and a right taken out
    # of the matrix here would otherwise only show up on a fresh install.
    for code in ("branch_manager", "insurance_auditor", "accountant"):
        assert registry.P.CHART_UNCOMPLETE in registry.ROLE_MATRIX[code], code
    assert registry.P.CHART_UNCOMPLETE in registry.ALL_PERMISSIONS
    labelled = {codename for _, _, rows in registry.PERMISSION_CATALOGUE for codename, _, _ in rows}
    assert registry.P.CHART_UNCOMPLETE in labelled
    assert registry.P.CHART_UNCOMPLETE not in registry.ROLE_MATRIX[registry.RoleCode.DOCTOR]
    assert registry.P.CHART_UNCOMPLETE not in registry.ROLE_MATRIX[registry.RoleCode.RECEPTION]

    held = {
        code: set(Role.objects.get(code=code).permissions.values_list("codename", flat=True))
        for code in ("branch_manager", "insurance_auditor", "accountant", "doctor", "reception")
    }
    for code in ("branch_manager", "insurance_auditor", "accountant"):
        assert "chart.uncomplete" in held[code], code
    # Completing stays the clinician's: the doctor holds chart.complete and not this.
    assert "chart.complete" in held["doctor"]
    assert "chart.uncomplete" not in held["doctor"]
    # And the desk that takes no money decisions holds neither.
    assert not {"chart.complete", "chart.uncomplete"} & held["reception"]
    # The owner holds everything in code, whatever the rows say.
    assert world["users"]["owner"].has_permission_code("chart.uncomplete")


def test_the_migration_hands_a_running_centre_the_new_right(seeded):
    """sync_roles grants a codename only the first time the system sees it, so a role that already
    exists never picks one up. The migration is the only path that gives a running centre's
    manager, reviewer and accountant chart.uncomplete, and this fails if it stops granting."""
    from importlib import import_module

    from django.apps import apps as django_apps

    migration = import_module("apps.core.migrations.0015_chart_uncomplete_rights")
    for code in ("branch_manager", "accountant", "insurance_auditor"):
        Role.objects.get(code=code).permissions.filter(codename="chart.uncomplete").delete()
    migration.grant(django_apps, None)
    for code in ("branch_manager", "accountant", "insurance_auditor"):
        assert (
            Role.objects.get(code=code).permissions.filter(codename="chart.uncomplete").exists()
        ), code


def test_a_planned_entry_leaves_the_chart_and_the_change_log_keeps_it(world, ctype):
    entry = record(world, ctype)
    assert entry.pk in chart_ids(world, world["c"]["manager"])

    gone = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت على السن الغلط"}, format="json"
    )
    assert gone.status_code == 204, gone.content

    # Off the chart, and off it for every reader.
    assert entry.pk not in chart_ids(world, world["c"]["manager"])
    row = ToothEntry.all_objects.get(pk=entry.pk)
    assert row.is_deleted and row.deleted_at is not None
    assert row.deleted_by_id == world["users"]["manager"].pk

    # The record survives: who, when, and what it was.
    audit = AuditLog.objects.get(
        object_type="chart.ToothEntry", object_id=str(entry.pk), action="chart.entry.delete"
    )
    assert audit.actor_id == world["users"]["manager"].pk
    assert audit.before["status"] == "planned"
    assert audit.before["tooth"] == "16"
    assert audit.before["procedure"] == ctype.name_ar
    # The reason the desk typed is on the row: a soft delete that cannot say why it went is the one
    # line in the log nobody can act on later (reviewer, 8 Dec).
    assert audit.reason == "اتسجلت على السن الغلط"


def test_deleting_needs_one_of_the_two_rights(world, ctype):
    """Reception takes money but does not undo a procedure: refused, and nothing is deleted."""
    entry = record(world, ctype)
    refused = world["c"]["reception"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "مش إجراء"}, format="json"
    )
    assert refused.status_code == 403
    assert ToothEntry.objects.filter(pk=entry.pk).exists()
    assert entry.pk in chart_ids(world, world["c"]["reception"])


def test_a_delete_carries_a_reason_and_the_audit_keeps_it(world, ctype):
    """No reason, no delete: the dialog asks for one and the service refuses without it."""
    entry = record(world, ctype)

    blank = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "   "}, format="json"
    )
    assert blank.status_code == 400 and code_of(blank) == "delete_reason_required"
    assert ToothEntry.objects.filter(pk=entry.pk).exists()
    assert entry.pk in chart_ids(world, world["c"]["manager"])

    gone = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "العيادة سجلتها مرتين"}, format="json"
    )
    assert gone.status_code == 204, gone.content
    audit = AuditLog.objects.get(
        object_type="chart.ToothEntry", object_id=str(entry.pk), action="chart.entry.delete"
    )
    assert audit.reason == "العيادة سجلتها مرتين"


def test_a_completed_procedure_keeps_its_bill(world, ctype):
    """The money rule does not move: a completion that issued a bill cannot be deleted off it."""
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    assert entry.invoice_line_id is not None

    refused = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت غلط"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "entry_invoiced"
    entry.refresh_from_db()
    assert entry.status == "completed" and not entry.is_deleted
    assert entry.pk in chart_ids(world, world["c"]["manager"])


def test_an_approval_asked_and_unanswered_refuses_the_delete(world, ctype):
    """The company is holding a request: cancel it first, then delete."""
    from apps.chart.tests.test_chart_queries import corporate_patient

    link(world, ctype)
    _, patient = corporate_patient(world)
    entry = record(world, ctype, patient_id=patient.pk)
    asked = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/", {}, format="json"
    )
    assert asked.status_code == 201, asked.content

    refused = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت غلط"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "approval_pending"
    entry.refresh_from_db()
    assert not entry.is_deleted


def test_taking_a_completion_back_answers_to_chart_uncomplete_alone(world, ctype):
    """The manager holds chart.uncomplete and not chart.complete, and can still take it back.

    A cash completion is the patient's own money, which is the only money this door moves; the bill
    the completion issued is voided first, because a live bill answers `entry_invoiced`. A covered
    completion is the undo request's job, and the tests below pin that.
    """
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    void(user=world["users"]["owner"], invoice_id=bill.pk, reason="recorded on the wrong tooth")
    entry.refresh_from_db()
    assert entry.company_share_pt == 0 and entry.invoice_line_id is None

    manager = world["users"]["manager"]
    assert manager.has_permission_code("chart.uncomplete")
    assert not manager.has_permission_code("chart.complete")
    back = world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry.pk}/", {"status": "planned"}, format="json"
    )
    assert back.status_code == 200, back.content
    entry.refresh_from_db()
    assert entry.status == "planned"


def covered(world, ctype):
    """A completion the company covers in full: the company's money, no patient share, no bill.

    This is the row the reviewer measured on 8 Dec: it went back to planned and kept its claim
    line.
    """
    link(world, ctype)
    company = Company.objects.create(
        name="شركة كاملة", kind=CompanyKind.PERCENT, share_percent_bp=10000
    )
    entry = complete(world, corporate_patient(world, company), ctype)
    assert entry.company_share_pt > 0 and entry.patient_share_pt == 0
    assert entry.invoice_line_id is None
    return entry, company


def test_a_company_share_stops_the_revert_and_says_where_to_go(world, ctype):
    """A third party's money leaves through the undo request, never through the row (rule 37)."""
    entry, _ = covered(world, ctype)
    manager = world["users"]["manager"]
    assert manager.has_permission_code("chart.uncomplete")

    refused = world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry.pk}/", {"status": "planned"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "entry_company_share"
    entry.refresh_from_db()
    assert entry.status == "completed" and entry.company_share_pt > 0


def test_a_live_claim_line_stops_the_revert_even_with_no_share_left(world, ctype):
    """The line is the payer's paper: a row that no longer stands leaves it pointing nowhere."""
    entry, company = covered(world, ctype)
    ToothEntry.objects.filter(pk=entry.pk).update(company_share_pt=0)
    entry.refresh_from_db()
    batch = ClaimBatch.objects.create(company=company, month=date(2026, 12, 1))
    ClaimLine.objects.create(batch=batch, entry=entry, amount_pt=250_000)

    refused = world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry.pk}/", {"status": "planned"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "entry_company_share"
    entry.refresh_from_db()
    assert entry.status == "completed"
    assert ClaimLine.objects.filter(entry=entry, is_deleted=False).exists()


def test_the_delete_refuses_a_company_procedure_and_leaves_it_on_the_chart(world, ctype):
    """The delete is the other door out of completed, and it answers to the same rule."""
    entry, _ = covered(world, ctype)

    refused = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت غلط"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "entry_company_share"
    entry.refresh_from_db()
    assert not entry.is_deleted and entry.status == "completed"
    listed = world["c"]["manager"].get(f"/api/v1/patients/{entry.patient_id}/chart/").json()
    assert entry.pk in [row["id"] for row in listed["entries"]]


def test_entering_completed_still_needs_chart_complete(world, ctype):
    """chart.uncomplete does not complete anything: the clinician's right is not implied."""
    link(world, ctype)
    entry = record(world, ctype)
    refused = world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry.pk}/", {"status": "completed"}, format="json"
    )
    assert refused.status_code == 403

    entry.refresh_from_db()
    assert entry.status == "planned"
    with pytest.raises(PermissionDeniedForRole):
        set_entry_status(user=world["users"]["reception"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.status == "planned"


def test_the_accountant_holds_the_whole_chart_row(world):
    """Youssef, 07:53: he reads everything normally, edits normally, and completes too."""
    from apps.core import permissions_registry as registry

    for code in ("chart.read", "chart.write", "chart.complete", "chart.uncomplete"):
        assert code in registry.ROLE_MATRIX["accountant"], code
        assert Role.objects.get(code="accountant").permissions.filter(codename=code).exists(), code


def test_the_migration_hands_the_accountant_the_chart_rights(seeded):
    """sync_roles seeds a codename once, so a running centre needs the migration to catch up."""
    from importlib import import_module

    from django.apps import apps as django_apps

    migration = import_module("apps.core.migrations.0016_accountant_chart_rights")
    Role.objects.get(code="accountant").permissions.filter(codename__startswith="chart.").delete()
    migration.grant(django_apps, None)
    for code in ("chart.read", "chart.write", "chart.complete", "chart.uncomplete"):
        assert Role.objects.get(code="accountant").permissions.filter(codename=code).exists(), code


def test_the_accountant_reads_the_chart_and_takes_a_completion_back(world, ctype):
    """A cash completion, its bill voided: the accountant reads the chart and reverts the row."""
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    void(user=world["users"]["owner"], invoice_id=bill.pk, reason="recorded on the wrong tooth")

    chart = world["c"]["accountant"].get(f"/api/v1/patients/{world['patient']}/chart/")
    assert chart.status_code == 200, chart.content
    back = world["c"]["accountant"].patch(
        f"/api/v1/chart/entries/{entry.pk}/",
        {"status": "planned", "reason": "اتسجلت على السن الغلط"},
        format="json",
    )
    assert back.status_code == 200, back.content
    entry.refresh_from_db()
    assert entry.status == "planned"


def test_the_statement_stops_charging_a_deleted_completion(world, ctype):
    """The one place this goes wrong quietly: a charge for a procedure that no longer exists."""
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    # The completion issued its own bill; voiding it leaves the completion, not the charge.
    bill = Invoice.objects.get(pk=entry.invoice_line.invoice_id)
    void(user=world["users"]["owner"], invoice_id=bill.pk, reason="recorded on the wrong tooth")
    entry.refresh_from_db()
    assert entry.invoice_line_id is None

    before = world["c"]["manager"].get(f"/api/v1/patients/{world['patient']}/statement/").json()
    assert before["totals"]["charged"] == "3000.00"
    assert any(row["kind"] == "charge" and ctype.name_ar in row["label"] for row in before["rows"])

    gone = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت على السن الغلط"}, format="json"
    )
    assert gone.status_code == 204, gone.content

    after = world["c"]["manager"].get(f"/api/v1/patients/{world['patient']}/statement/").json()
    assert after["totals"]["charged"] == "0.00"
    assert not any(
        row["kind"] == "charge" and ctype.name_ar in row["label"] for row in after["rows"]
    )


def company_money_row(world, ctype, share_percent_bp=5000):
    """A completion the company is part of, with a bill on the patient's share and a claim line.

    This is the row the reviewer measured on 8 Dec: the two exits left its claim line behind.
    """
    link(world, ctype)
    company = Company.objects.create(
        name="شركة نص", kind=CompanyKind.PERCENT, share_percent_bp=share_percent_bp
    )
    patient_id = corporate_patient(world, company)
    entry = complete(world, patient_id, ctype)
    assert entry.company_share_pt > 0 and entry.invoice_line_id is not None
    batch = ClaimBatch.objects.create(company=company, month=date(2026, 12, 1))
    ClaimLine.objects.create(batch=batch, entry=entry, amount_pt=entry.company_share_pt)
    return entry, patient_id, company


def test_the_owners_delete_reverses_company_money_then_takes_the_row_off(world, ctype):
    """Youssef, 07:53: the owner does not ask himself for an acceptance he would be giving.

    The undo runs in the same click - reversal line, freeze onto it, the month's claim following -
    and only then does the row leave the chart, with its own audit row and the reason on it.
    """
    from apps.billing.models import InvoiceLine
    from apps.billing.selectors import patient_balance_pt

    entry, patient_id, _ = company_money_row(world, ctype)
    charge = entry.invoice_line
    owner = world["users"]["owner"]
    assert patient_balance_pt(owner, patient_id) == entry.patient_share_pt == 150_000

    gone = world["c"]["owner"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت على السن الغلط"}, format="json"
    )
    assert gone.status_code == 204, gone.content

    entry.refresh_from_db()
    assert entry.is_deleted and entry.status == "planned"
    # The claim line did not outlive the entry, and the bill carries the reversal.
    assert not ClaimLine.objects.filter(entry=entry, is_deleted=False).exists()
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1
    assert patient_balance_pt(owner, patient_id) == 0
    statement = world["c"]["owner"].get(f"/api/v1/patients/{patient_id}/statement/").json()
    assert statement["totals"]["charged"] == "0.00"
    # Two rows in the change log, and the reason the desk typed is on the delete.
    assert AuditLog.objects.filter(
        action="chart.undo.request", object_type="chart.UndoRequest"
    ).exists()
    deleted = AuditLog.objects.get(action="chart.entry.delete", object_id=str(entry.pk))
    assert deleted.reason == "اتسجلت على السن الغلط"
    # What the row WAS, not what the reversal left behind (reviewer, 8 Dec): the log would
    # otherwise say planned with no money, which is the one thing it exists to keep.
    assert deleted.before["status"] == "completed"
    assert deleted.before["company_share_pt"] > 0
    assert deleted.before["patient_share_pt"] > 0


def test_the_owners_revert_leaves_the_row_at_planned_with_the_reversal_beside_it(world, ctype):
    """The other exit: the same undo, and the row stays on the chart at planned."""
    from apps.billing.models import InvoiceLine

    entry, _, _ = company_money_row(world, ctype)
    charge = entry.invoice_line

    back = world["c"]["owner"].patch(
        f"/api/v1/chart/entries/{entry.pk}/",
        {"status": "planned", "reason": "الشركة رجعت بعد الإكمال"},
        format="json",
    )
    assert back.status_code == 200, back.content

    entry.refresh_from_db()
    assert entry.status == "planned" and not entry.is_deleted
    assert entry.company_share_pt == 0
    assert InvoiceLine.all_objects.filter(reversal_of=charge, is_deleted=False).count() == 1
    assert not ClaimLine.objects.filter(entry=entry, is_deleted=False).exists()


def test_the_manager_is_refused_on_company_money_and_nothing_is_written(world, ctype):
    """chart.undo_direct is the owner's and the reviewer's: a manager moves no company money."""
    from apps.billing.models import InvoiceLine
    from apps.billing.selectors import patient_balance_pt

    entry, patient_id, _ = company_money_row(world, ctype)
    charge = entry.invoice_line
    balance = patient_balance_pt(world["users"]["owner"], patient_id)

    refused = world["c"]["manager"].delete(
        f"/api/v1/chart/entries/{entry.pk}/", {"reason": "اتسجلت غلط"}, format="json"
    )
    assert refused.status_code == 409 and code_of(refused) == "entry_company_share"

    entry.refresh_from_db()
    assert not entry.is_deleted and entry.status == "completed"
    assert not InvoiceLine.all_objects.filter(reversal_of=charge).exists()
    assert ClaimLine.objects.filter(entry=entry, is_deleted=False).exists()
    assert patient_balance_pt(world["users"]["owner"], patient_id) == balance
    assert not AuditLog.objects.filter(
        action="chart.entry.delete", object_id=str(entry.pk)
    ).exists()
