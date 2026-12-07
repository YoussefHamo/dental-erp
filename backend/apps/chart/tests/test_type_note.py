"""The "بحاجة لأشعة" note is a setting per procedure type (Youssef, 7 Dec).

Edited from the prices screen by pricing.manage, read by pricing.read, a warning and never a block.
"""

from __future__ import annotations

import importlib

import pytest
from django.apps import apps as live_apps

from apps.billing.models import Procedure
from apps.chart.models import ProcedureType
from apps.core.models import AuditLog
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db

URL = "/api/v1/chart/procedure-types/"


@pytest.fixture
def kind(db):
    row, _ = ProcedureType.objects.get_or_create(
        code="composite1",
        defaults={"name_ar": "كمبوزيت كلاس 1", "color": "#2563EB", "sort": 0},
    )
    ProcedureType.objects.filter(pk=row.pk).update(xray_note=False)
    row.refresh_from_db()
    return row


@pytest.fixture
def owner(make_user):
    return logged_in_client(make_user("owner"))


def test_a_manager_of_prices_turns_the_note_on_and_it_is_audited(owner, kind):
    r = owner.patch(f"{URL}{kind.pk}/", {"xray_note": True}, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["xray_note"] is True
    kind.refresh_from_db()
    assert kind.xray_note is True
    row = AuditLog.objects.get(object_type="chart.ProcedureType", object_id=str(kind.pk))
    assert row.before == {"xray_note": False}
    assert row.after == {"xray_note": True}


def test_setting_it_to_what_it_already_is_writes_no_audit_row(owner, kind):
    assert owner.patch(f"{URL}{kind.pk}/", {"xray_note": False}, format="json").status_code == 200
    assert not AuditLog.objects.filter(object_type="chart.ProcedureType").exists()


def test_the_list_carries_the_flag_for_anyone_who_reads_prices(owner, kind):
    r = owner.get(URL)
    assert r.status_code == 200, r.json()
    row = next(t for t in r.json()["types"] if t["id"] == kind.pk)
    assert row["xray_note"] is False


def test_without_pricing_manage_the_write_is_refused_and_nothing_changes(make_user, kind):
    reception = logged_in_client(make_user("reception", ["MI"]))
    r = reception.patch(f"{URL}{kind.pk}/", {"xray_note": True}, format="json")
    assert r.status_code == 403, r.json()
    kind.refresh_from_db()
    assert kind.xray_note is False
    assert not AuditLog.objects.filter(object_type="chart.ProcedureType").exists()


def test_a_signed_out_caller_gets_401_on_both_verbs(kind):
    from apps.core.tests.helpers import web_client

    anon = web_client()
    assert anon.get(URL).status_code in (401, 403)
    assert anon.patch(f"{URL}{kind.pk}/", {"xray_note": True}, format="json").status_code in (
        401,
        403,
    )


def test_an_unknown_type_is_a_404(owner):
    assert owner.patch(f"{URL}999999/", {"xray_note": True}, format="json").status_code == 404


def test_the_body_takes_the_flag_and_nothing_else(owner, kind):
    r = owner.patch(f"{URL}{kind.pk}/", {"xray_note": True, "name_ar": "x"}, format="json")
    assert r.status_code == 400, r.json()
    kind.refresh_from_db()
    assert kind.name_ar == "كمبوزيت كلاس 1"


def test_the_migration_seeds_the_four_categories_and_no_other():
    seed = importlib.import_module("apps.chart.migrations.0016_proceduretype_xray_note").seed_notes
    made = {}
    for category in ["عصب", "تركيبات", "جراحة", "زرع", "حشو"]:
        proc = Procedure.objects.create(
            code=f"T-{len(made)}", name_ar=f"إجراء {category}", category=category
        )
        made[category] = ProcedureType.objects.create(
            code=f"seed-{len(made)}",
            name_ar=f"نوع {category}",
            color="#000000",
            sort=50,
            billing_procedure=proc,
        )
    ProcedureType.objects.update(xray_note=False)
    seed(live_apps, None)
    for category, row in made.items():
        row.refresh_from_db()
        assert row.xray_note is (category != "حشو"), category


def test_the_service_refuses_on_its_own_without_pricing_manage(make_user, kind):
    # The view already refuses; the service is the second check, for any other caller.
    from apps.chart.services import set_type_note
    from apps.core.errors import PermissionDeniedForRole

    with pytest.raises(PermissionDeniedForRole):
        set_type_note(user=make_user("reception", ["MI"]), type_id=kind.pk, xray_note=True)
    kind.refresh_from_db()
    assert kind.xray_note is False
