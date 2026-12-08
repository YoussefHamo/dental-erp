"""Finishing a procedure, taking a completion back, and deleting it from the chart (Youssef, 8 Dec).

Youssef's design: the buttons sit on the row itself. Complete is the clinician's right
(chart.complete). Taking a completion back, and deleting the entry outright, is the money side of
the same act, so it answers to chart.uncomplete as well - held by the branch manager, the company
reviewer and the accountant. A delete is a soft delete: the row leaves the chart and the statement,
and the change log keeps who deleted it, when, and what its status and money were.

Every gate here is asserted both ways, and the delete tests are what stop the statement quietly
charging a procedure that no longer exists.
"""

from __future__ import annotations

import pytest

from apps.billing.models import Invoice
from apps.billing.services.invoices import void
from apps.billing.tests.helpers import code_of
from apps.chart.models import ToothEntry
from apps.chart.services import set_entry_status
from apps.chart.tests.test_money import complete, link
from apps.core.errors import PermissionDeniedForRole
from apps.core.models import AuditLog, Role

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

    gone = world["c"]["manager"].delete(f"/api/v1/chart/entries/{entry.pk}/")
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


def test_deleting_needs_one_of_the_two_rights(world, ctype):
    """Reception takes money but does not undo a procedure: refused, and nothing is deleted."""
    entry = record(world, ctype)
    refused = world["c"]["reception"].delete(f"/api/v1/chart/entries/{entry.pk}/")
    assert refused.status_code == 403
    assert ToothEntry.objects.filter(pk=entry.pk).exists()
    assert entry.pk in chart_ids(world, world["c"]["reception"])


def test_a_completed_procedure_keeps_its_bill(world, ctype):
    """The money rule does not move: a completion that issued a bill cannot be deleted off it."""
    link(world, ctype)
    entry = complete(world, world["patient"], ctype)
    assert entry.invoice_line_id is not None

    refused = world["c"]["manager"].delete(f"/api/v1/chart/entries/{entry.pk}/")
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

    refused = world["c"]["manager"].delete(f"/api/v1/chart/entries/{entry.pk}/")
    assert refused.status_code == 409 and code_of(refused) == "approval_pending"
    entry.refresh_from_db()
    assert not entry.is_deleted


def test_taking_a_completion_back_answers_to_chart_uncomplete_alone(world, ctype):
    """The manager holds chart.uncomplete and not chart.complete, and can still take it back.

    A completion that billed nothing is the clean case: the company covers the whole price, so the
    patient share is zero and no invoice line is made.
    """
    from apps.insurance.models import Company, CompanyKind

    link(world, ctype)
    company = Company.objects.create(
        name="شركة كاملة", kind=CompanyKind.PERCENT, share_percent_bp=10000
    )
    body = {
        "full_name": "سلمى فؤاد",
        "phone_raw": "0100 991 8877",
        "payer_type": "corporate",
        "company": company.pk,
        "medical_card_number": "NC-2026-0777",
    }
    from apps.patients.tests.helpers import payload

    created = world["c"]["reception"].post("/api/v1/patients/", payload(**body), format="json")
    assert created.status_code == 201, created.content
    patient_id = created.json()["id"]
    done = world["c"]["doctor"].post(
        f"/api/v1/patients/{patient_id}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": ctype.pk,
            "status": "completed",
        },
        format="json",
    )
    assert done.status_code == 201, done.content
    entry = ToothEntry.objects.get(pk=done.json()["id"])
    assert entry.patient_share_pt == 0 and entry.invoice_line_id is None

    manager = world["users"]["manager"]
    assert manager.has_permission_code("chart.uncomplete")
    assert not manager.has_permission_code("chart.complete")
    back = world["c"]["manager"].patch(
        f"/api/v1/chart/entries/{entry.pk}/", {"status": "planned"}, format="json"
    )
    assert back.status_code == 200, back.content
    entry.refresh_from_db()
    assert entry.status == "planned"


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
        set_entry_status(user=world["users"]["accountant"], entry=entry, status="completed")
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

    gone = world["c"]["manager"].delete(f"/api/v1/chart/entries/{entry.pk}/")
    assert gone.status_code == 204, gone.content

    after = world["c"]["manager"].get(f"/api/v1/patients/{world['patient']}/statement/").json()
    assert after["totals"]["charged"] == "0.00"
    assert not any(
        row["kind"] == "charge" and ctype.name_ar in row["label"] for row in after["rows"]
    )
