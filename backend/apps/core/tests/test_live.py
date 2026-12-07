"""The live signal: one cheap question every open screen asks on the same five-second beat.

Main, 6 Dec: the answer has to cost one indexed read per thing and nothing else, because the
whole design rests on it being cheap. These tests pin the shape of the answer, that a write moves
the right stamp, and that a branch the caller cannot see is refused rather than answered.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.tests import conftest as billing_world
from apps.chart.models import ProcedureType, ToothEntry
from apps.core.models import Notification
from apps.core.tests.helpers import logged_in_client

world = billing_world.world

pytestmark = pytest.mark.django_db

URL = "/api/v1/live/"


@pytest.fixture
def desk(world):
    return world["c"]["reception"]


def live(client, branch_id, **params):
    response = client.get(URL, {"branch": branch_id, **params})
    assert response.status_code == 200, response.content
    return response.json()


def test_the_answer_is_the_three_stamps(world, desk):
    body = live(desk, world["branch"].pk)
    assert body["branch"] == world["branch"].pk
    assert set(body) == {"now", "branch", "appointments", "chart", "notifications"}
    assert body["appointments"] is None and body["chart"] is None
    assert body["notifications"] is None


def test_a_booking_moves_the_appointment_stamp(world, desk):
    before = live(desk, world["branch"].pk)["appointments"]
    start = timezone.now().replace(second=0, microsecond=0)
    Appointment.objects.create(
        patient_id=world["patient"],
        doctor=world["doctor"],
        branch=world["branch"],
        start=start,
        end=start + timedelta(minutes=30),
    )
    after = live(desk, world["branch"].pk)["appointments"]
    assert after is not None and (before is None or after > before)


def test_a_chart_entry_moves_the_chart_stamp(world, desk):
    kind = ProcedureType.objects.create(
        code="LIVEFILL",
        name_ar="حشو",
        color="#123456",
        billing_procedure_id=world["procs"]["FILL"],
    )
    before = live(desk, world["branch"].pk)["chart"]
    ToothEntry.objects.create(
        patient_id=world["patient"],
        branch=world["branch"],
        dentition="permanent",
        tooth="16",
        procedure_type=kind,
        doctor=world["doctor"],
    )
    after = live(desk, world["branch"].pk)["chart"]
    assert after is not None and (before is None or after > before)


def test_a_notification_moves_the_notification_stamp(world, desk):
    user = world["users"]["reception"]
    before = live(desk, world["branch"].pk)["notifications"]
    Notification.objects.create(user=user, kind="test", title_ar="إشعار", body_ar="")
    after = live(desk, world["branch"].pk)["notifications"]
    assert after is not None and (before is None or after > before)


def test_since_answers_changed_in_one_word(world, desk):
    body = live(desk, world["branch"].pk)
    assert live(desk, world["branch"].pk, since=body["now"])["changed"] is False
    Notification.objects.create(
        user=world["users"]["reception"], kind="test", title_ar="إشعار", body_ar=""
    )
    assert live(desk, world["branch"].pk, since=body["now"])["changed"] is True


def test_a_branch_outside_the_callers_scope_is_refused(world, desk):
    from apps.core.models import Branch

    other = Branch.objects.exclude(pk=world["branch"].pk).first()
    response = desk.get(URL, {"branch": other.pk})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "branch_not_allowed"
    assert desk.get(URL, {"branch": "not-a-number"}).status_code == 403


def test_the_answer_costs_one_read_per_thing(world, desk):
    """Auth plus three indexed aggregates, and nothing else: no rows are fetched to build it."""
    with CaptureQueriesContext(connection) as caught:
        live(desk, world["branch"].pk)
    stamps = [
        q["sql"]
        for q in caught.captured_queries
        if "MAX(" in q["sql"].upper() and "updated_at" in q["sql"]
    ]
    assert len(stamps) == 3, caught.captured_queries
    for sql in stamps:
        assert "LIMIT" not in sql.upper()  # an aggregate over an index, not a page of rows
    # The rest is the session, the user and the role's permissions: the answer itself adds three.
    assert len(caught.captured_queries) <= 12, caught.captured_queries


def test_an_owner_with_no_branch_of_their_own_still_asks_by_branch(world):
    """The owner sees every branch, so the question is scoped by the branch on screen."""
    owner = logged_in_client(world["users"]["owner"])
    assert live(owner, world["branch"].pk)["branch"] == world["branch"].pk


def test_the_poll_has_its_own_throttle_scope():
    """Five seconds a screen is twelve a minute a tab; the app's ordinary 100 a minute would
    throttle the poll itself for anyone with a few tabs open."""
    from apps.core.api.live_views import LiveView
    from config.settings import base as base_settings

    # The deployed rates, not the test ones: the test settings raise every scope to 100000.
    rates = base_settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    scope = LiveView.throttle_classes[0].scope
    assert scope == "live"
    live = int(rates["live"].split("/")[0])
    ordinary = int(rates["user"].split("/")[0])
    assert live >= ordinary * 2
    assert live >= 240  # twenty tabs on the five-second beat


def test_the_chart_stamp_can_be_asked_for_one_patient(world, desk):
    """A doctor's open chart asks about its own file: another patient's entry must not move it."""
    from apps.patients.models import Patient
    from apps.patients.tests.helpers import payload

    kind = ProcedureType.objects.create(
        code="LIVEPAT",
        name_ar="حشو",
        color="#123456",
        billing_procedure_id=world["procs"]["FILL"],
    )
    made = desk.post(
        "/api/v1/patients/",
        payload(full_name="سلمى حسن اختبار", phone_raw="01212340099"),
        format="json",
    )
    assert made.status_code == 201, made.content
    other = Patient.objects.get(pk=made.json()["id"])
    mine = Patient.objects.get(pk=world["patient"])
    before = live(desk, world["branch"].pk, patient=mine.pk)["chart"]
    ToothEntry.objects.create(
        patient=other,
        branch=world["branch"],
        dentition="permanent",
        tooth="26",
        procedure_type=kind,
        doctor=world["doctor"],
    )
    assert live(desk, world["branch"].pk, patient=mine.pk)["chart"] == before
    assert live(desk, world["branch"].pk)["chart"] is not None  # the branch still sees it

    ToothEntry.objects.create(
        patient=mine,
        branch=world["branch"],
        dentition="permanent",
        tooth="16",
        procedure_type=kind,
        doctor=world["doctor"],
    )
    assert live(desk, world["branch"].pk, patient=mine.pk)["chart"] is not None


def test_deleting_the_newest_row_does_not_move_the_stamp_backwards(world, desk):
    """The stamp carries the deleted rows too, so a delete is a change like any other.

    A stamp that could go backwards would answer `changed: false` to a client holding the old one
    (reviewer, 6 Dec). The cheapest correct fix is the one taken: the newest `updated_at` over the
    deleted rows as well, because a soft delete writes a newer one.
    """
    start = timezone.now().replace(second=0, microsecond=0)
    visit = Appointment.objects.create(
        patient_id=world["patient"],
        doctor=world["doctor"],
        branch=world["branch"],
        start=start,
        end=start + timedelta(minutes=30),
    )
    before = live(desk, world["branch"].pk)["appointments"]
    assert before is not None
    visit.delete()
    after = live(desk, world["branch"].pk)["appointments"]
    assert after >= before, (before, after)


def test_since_survives_an_unencoded_offset_and_refuses_nonsense(world, desk):
    """An unencoded `+00:00` arrives as a space. Reading it back is right; silence is not."""
    body = live(desk, world["branch"].pk)
    spaced = body["now"].replace("+", " ")
    assert live(desk, world["branch"].pk, since=spaced)["changed"] is False
    response = desk.get(URL, {"branch": world["branch"].pk, "since": "yesterday-ish"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_since"


def test_the_demo_seed_leaves_chart_entries_for_two_patients(world):
    """The chart stamp had no rows behind it in a review database (reviewer, 6 Dec)."""
    from apps.chart.models import ProcedureType, ToothEntry
    from apps.core.management.commands.seed_demo_day import Command
    from apps.patients.models import Patient
    from apps.patients.tests.helpers import payload

    ProcedureType.objects.create(
        code="SEEDCHART",
        name_ar="حشو",
        color="#123456",
        billing_procedure_id=world["procs"]["FILL"],
    )
    desk = world["c"]["reception"]
    second = desk.post(
        "/api/v1/patients/",
        payload(full_name="سلمى حسن سيد", phone_raw="01212340111"),
        format="json",
    )
    assert second.status_code == 201, second.content
    patients = [
        Patient.objects.get(pk=world["patient"]),
        Patient.objects.get(pk=second.json()["id"]),
    ]
    assert len(patients) == 2
    made = Command()._chart(world["doctor"], patients)
    assert made == 2
    assert ToothEntry.objects.filter(patient=patients[0]).exists()
    assert ToothEntry.objects.filter(patient=patients[1]).exists()
    # Running it again writes nothing twice.
    assert Command()._chart(world["doctor"], patients) == 0
