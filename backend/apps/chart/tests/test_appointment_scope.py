"""The chart opened from a visit follows the calendar's rule, not a looser one.

Main, 5 Dec: opening the chart from an appointment must not let a doctor chart into a visit that
is not theirs or not in their branch. The entry keeps the visit it was created from, even after
that visit is moved to another day, and the patient-file path keeps working with no visit at all.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.tests import conftest as billing_world
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry
from apps.core.errors import ValidationFailed
from apps.patients.models import Patient

world = billing_world.world

pytestmark = pytest.mark.django_db


@pytest.fixture
def patient_obj(world):
    return Patient.objects.get(pk=world["patient"])


@pytest.fixture
def kind(world):
    return ProcedureType.objects.create(
        code="FILLVISIT",
        name_ar="حشو",
        color="#123456",
        billing_procedure_id=world["procs"]["FILL"],
    )


def visit(world, doctor, hours=0, day_offset=0):
    """A visit on a fixed hour of today in Cairo, never from the clock: built as now + an hour it
    lands on tomorrow after 23:00 and a day-scoped test goes red every night (Main, 5 Dec)."""
    from apps.appointments.services.schedule import CAIRO

    start = timezone.now().astimezone(CAIRO).replace(hour=10, minute=0, second=0, microsecond=0)
    start = start + timedelta(hours=hours, days=day_offset)
    return Appointment.objects.create(
        patient_id=world["patient"],
        doctor=doctor,
        branch=world["branch"],
        start=start,
        end=start + timedelta(minutes=30),
    )


def test_a_doctor_cannot_chart_into_another_doctors_visit(world, patient_obj, kind):
    """The calendar shows a doctor only their own visits; the chart from a visit does the same."""
    theirs = visit(world, world["consultant"])
    with pytest.raises(ValidationFailed) as exc:
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="16",
            procedure_type_id=kind.pk,
            status="planned",
            appointment_id=theirs.pk,
        )
    assert exc.value.code == "bad_appointment"


def test_a_doctor_charts_into_their_own_visit_and_the_entry_keeps_it(
    world, patient_obj, kind
):
    mine = visit(world, world["doctor"])
    entry = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="16",
        procedure_type_id=kind.pk,
        status="planned",
        appointment_id=mine.pk,
    )
    assert entry.appointment_id == mine.pk

    # The visit moves to another day: the entry still names the visit it was charted in.
    mine.start = mine.start + timedelta(days=3)
    mine.end = mine.end + timedelta(days=3)
    mine.save(update_fields=["start", "end"])
    entry.refresh_from_db()
    assert entry.appointment_id == mine.pk


def test_a_visit_that_is_not_this_patients_is_refused(world, patient_obj, kind):
    from apps.patients.tests.helpers import payload

    other = (
        world["c"]["reception"]
        .post(
            "/api/v1/patients/",
            payload(full_name="سلمى فتحي", phone_raw="0100 555 1122"),
            format="json",
        )
        .json()["id"]
    )
    elsewhere = Appointment.objects.create(
        patient_id=other,
        doctor=world["doctor"],
        branch=world["branch"],
        start=timezone.now() + timedelta(hours=2),
        end=timezone.now() + timedelta(hours=2, minutes=30),
    )
    with pytest.raises(ValidationFailed) as exc:
        record_entry(
            user=world["doctor"],
            patient=patient_obj,
            dentition="permanent",
            tooth="16",
            procedure_type_id=kind.pk,
            status="planned",
            appointment_id=elsewhere.pk,
        )
    assert exc.value.code == "bad_appointment"


def test_the_api_refuses_another_doctors_visit_with_a_plain_400(world, patient_obj, kind):
    """The doctor sees a refusal on the chart screen, not a 500 and not a silent success."""
    from apps.core.tests.helpers import logged_in_client

    theirs = visit(world, world["consultant"])
    client = logged_in_client(world["doctor"])
    r = client.post(
        f"/api/v1/patients/{patient_obj.pk}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": kind.pk,
            "status": "planned",
            "appointment": theirs.pk,
        },
        format="json",
    )
    assert r.status_code == 400, r.content
    assert r.json()["error"]["code"] == "bad_appointment"


def test_the_manager_charts_into_any_visit_in_the_branch(world, patient_obj, kind):
    """The manager sees every visit in the branch on the calendar, so the chart follows that."""
    theirs = visit(world, world["consultant"])
    r = world["c"]["manager"].post(
        f"/api/v1/patients/{patient_obj.pk}/chart/entries/",
        {
            "dentition": "permanent",
            "tooth": "16",
            "procedure_type": kind.pk,
            "status": "planned",
            "appointment": theirs.pk,
        },
        format="json",
    )
    assert r.status_code == 201, r.content
    assert r.json()["appointment"] == theirs.pk


def test_one_tooth_cannot_be_completed_twice_on_one_day_whichever_path_comes_first(
    world, patient_obj, kind
):
    """The visit is the day, not the appointment (reviewer, 5 Dec).

    The calendar path carries an appointment and the patient-file path carries none. Keyed on the
    appointment, the two never saw each other and the same tooth was completed and charged twice.
    """
    from apps.chart.services import set_entry_status
    from apps.core.errors import InvariantViolation

    from_visit = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="31",
        procedure_type_id=kind.pk,
        status="planned",
        appointment_id=visit(world, world["doctor"]).pk,
    )
    set_entry_status(user=world["doctor"], entry=from_visit, status="completed")

    from_file = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="31",
        procedure_type_id=kind.pk,
        status="planned",
    )
    with pytest.raises(InvariantViolation) as exc:
        set_entry_status(user=world["doctor"], entry=from_file, status="completed")
    assert exc.value.code == "entry_already_completed"

    # And the other way round: the file first, the visit second.
    other = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="32",
        procedure_type_id=kind.pk,
        status="planned",
    )
    set_entry_status(user=world["doctor"], entry=other, status="completed")
    later = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="32",
        procedure_type_id=kind.pk,
        status="planned",
        # The same day, so the day-scoped guard is what decides: a visit that crosses midnight
        # would be a different day and a legitimate second completion.
        appointment_id=visit(world, world["doctor"], hours=0).pk,
    )
    with pytest.raises(InvariantViolation) as exc:
        set_entry_status(user=world["doctor"], entry=later, status="completed")
    assert exc.value.code == "entry_already_completed"


def test_a_visit_from_last_month_completed_today_blocks_todays_other_path(
    world, patient_obj, kind
):
    """The stamped day can be old while the work was done this morning (Main, 5 Dec).

    A completion recorded against a visit from 90 days ago carries that visit's day, so keyed on
    the stamped day alone today's completion on the same tooth never saw it: two entries, two
    charges.
    """
    from apps.chart.services import set_entry_status
    from apps.core.errors import InvariantViolation

    old_visit = visit(world, world["doctor"], day_offset=-90)
    from_visit = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="41",
        procedure_type_id=kind.pk,
        status="planned",
        appointment_id=old_visit.pk,
    )
    set_entry_status(user=world["doctor"], entry=from_visit, status="completed")
    from_visit.refresh_from_db()
    assert from_visit.completed_on != timezone.now().astimezone().date()

    from_file = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="41",
        procedure_type_id=kind.pk,
        status="planned",
    )
    with pytest.raises(InvariantViolation) as exc:
        set_entry_status(user=world["doctor"], entry=from_file, status="completed")
    assert exc.value.code == "entry_already_completed"


def test_a_visit_dated_tomorrow_completed_today_blocks_todays_other_path(
    world, patient_obj, kind
):
    """The mirror case: a visit dated tomorrow, completed this morning, carries tomorrow's day."""
    from apps.chart.services import set_entry_status
    from apps.core.errors import InvariantViolation

    tomorrow = visit(world, world["doctor"], day_offset=1)
    from_visit = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="42",
        procedure_type_id=kind.pk,
        status="planned",
        appointment_id=tomorrow.pk,
    )
    set_entry_status(user=world["doctor"], entry=from_visit, status="completed")

    from_file = record_entry(
        user=world["doctor"],
        patient=patient_obj,
        dentition="permanent",
        tooth="42",
        procedure_type_id=kind.pk,
        status="planned",
    )
    with pytest.raises(InvariantViolation) as exc:
        set_entry_status(user=world["doctor"], entry=from_file, status="completed")
    assert exc.value.code == "entry_already_completed"
