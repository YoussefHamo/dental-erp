"""The CRM over HTTP: one branch's log, and the channel a person is allowed to answer."""

from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.models import Branch, User, UserPermission
from apps.core.permissions_registry import P
from apps.core.tests.helpers import logged_in_client
from apps.crm.models import ContactLog
from apps.crm.selectors import today_in_cairo
from apps.patients.tests.helpers import payload

URL = "/api/v1/crm/contacts/"
TODAY = "/api/v1/crm/today/"
CAIRO = ZoneInfo("Africa/Cairo")


def _grant(user, *codes):
    for code in codes:
        UserPermission.objects.create(user=user, codename=code, effect="grant")
    return User.objects.get(pk=user.pk)


@pytest.fixture
def world(make_user):
    mi = _grant(make_user("reception", ["MI"]), P.CRM_CALL_CENTRE)
    sm = _grant(make_user("reception", ["SM"]), P.CRM_CALL_CENTRE)
    registrar = logged_in_client(make_user("reception", ["MI"]))
    patient = registrar.post("/api/v1/patients/", payload(), format="json").json()["id"]
    other = registrar.post(
        "/api/v1/patients/",
        payload(full_name="مريض تاني", phone_raw="0111 222 3333"),
        format="json",
    ).json()["id"]
    return {
        "mi": logged_in_client(mi),
        "sm": logged_in_client(sm),
        "patient": patient,
        "other_patient": other,
        "MI": Branch.objects.get(code="MI").pk,
        "SM": Branch.objects.get(code="SM").pk,
    }


def body(world, **over):
    base = {
        "patient": world["patient"],
        "channel": "call",
        "direction": "in",
        "outcome": "inquiry",
        "note": "سأل عن التكلفة",
        "branch": world["MI"],
    }
    base.update(over)
    return base


def test_the_log_shows_only_this_branchs_contacts(world):
    mine = world["mi"].post(URL, body(world), format="json")
    assert mine.status_code == 201, mine.json()
    theirs = world["sm"].post(URL, body(world, branch=world["SM"]), format="json")
    assert theirs.status_code == 201, theirs.json()

    seen_mi = world["mi"].get(f"{URL}?branch={world['MI']}").json()["results"]
    seen_sm = world["sm"].get(f"{URL}?branch={world['SM']}").json()["results"]
    assert [row["id"] for row in seen_mi] == [mine.json()["id"]]
    assert [row["id"] for row in seen_sm] == [theirs.json()["id"]]
    # Same patient behind both rows.
    assert seen_mi[0]["patient"]["id"] == seen_sm[0]["patient"]["id"] == world["patient"]
    assert ContactLog.objects.count() == 2


def test_another_branch_is_not_found_not_refused(world):
    assert world["mi"].get(f"{URL}?branch={world['SM']}").status_code == 404
    assert world["mi"].post(URL, body(world, branch=world["SM"]), format="json").status_code == 404


def test_a_channel_needs_its_capability(world):
    refused = world["mi"].post(URL, body(world, channel="whatsapp"), format="json")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "crm_channel_not_allowed"


def test_a_booking_or_a_complaint_must_exist_before_it_is_linked(world):
    booking = world["mi"].post(URL, body(world, outcome="booking"), format="json")
    assert booking.status_code == 409 and booking.json()["error"]["code"] == "crm_booking_required"
    complaint = world["mi"].post(URL, body(world, outcome="complaint"), format="json")
    assert (
        complaint.status_code == 409
        and complaint.json()["error"]["code"] == "crm_complaint_required"
    )


def test_the_day_is_three_counts_and_nothing_else(world, make_user):
    """The report: contacts per person per channel, bookings that came through the CRM, open
    complaints. A booking made at the desk is not a CRM booking."""
    assert world["mi"].post(URL, body(world), format="json").status_code == 201
    assert world["sm"].post(URL, body(world, branch=world["SM"]), format="json").status_code == 201

    doctor = make_user("doctor", ["MI"])
    day = today_in_cairo()
    start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
    Appointment.objects.create(
        branch_id=world["MI"],
        patient_id=world["patient"],
        doctor=doctor,
        start=start,
        end=start + timedelta(minutes=30),
        source="call_centre",
    )
    Appointment.objects.create(
        branch_id=world["MI"],
        patient_id=world["patient"],
        doctor=doctor,
        start=start + timedelta(hours=1),
        end=start + timedelta(hours=1, minutes=30),
    )

    summary = world["mi"].get(f"/api/v1/crm/today/?branch={world['MI']}").json()
    assert summary["date"] == day.isoformat()
    assert [row["count"] for row in summary["contacts"]] == [1]
    assert summary["contacts"][0]["channel"] == "call"
    assert summary["bookings"] == {"count": 1, "call_centre": 1, "moderation": 0}
    assert summary["open_complaints"] == 0


def test_a_contact_at_half_past_midnight_belongs_to_the_cairo_day(world):
    """00:30 in Cairo is 22:30 the evening before in UTC. The day is an instant pair, so the
    contact is on the Cairo day it was logged, not the one the server clock would file it under."""
    made = world["mi"].post(URL, body(world), format="json").json()
    early = datetime.combine(date(2026, 12, 6), time(0, 30), tzinfo=CAIRO)
    ContactLog.objects.filter(pk=made["id"]).update(created_at=early)
    assert early.astimezone(dt_timezone.utc).date() == date(2026, 12, 5)

    on_the_day = world["mi"].get(f"{URL}?branch={world['MI']}&date=2026-12-06").json()["results"]
    assert [row["id"] for row in on_the_day] == [made["id"]]
    day_before = world["mi"].get(f"{URL}?branch={world['MI']}&date=2026-12-05").json()["results"]
    assert day_before == []

    summary = world["mi"].get(f"{TODAY}?branch={world['MI']}&date=2026-12-06").json()
    assert [row["count"] for row in summary["contacts"]] == [1]


def test_a_booking_made_today_for_a_later_visit_counts_today(world, make_user):
    """The call centre books days ahead. The count is the work done today, so it follows the day the
    booking was made, not the day of the visit."""
    doctor = make_user("doctor", ["MI"])
    visit = timezone.now() + timedelta(days=9)
    assert visit.astimezone(CAIRO).date() != today_in_cairo()

    def book(offset_hours: int, source: str = ""):
        start = visit + timedelta(hours=offset_hours)
        return Appointment.objects.create(
            branch_id=world["MI"],
            patient_id=world["patient"],
            doctor=doctor,
            start=start,
            end=start + timedelta(minutes=30),
            source=source,
        )

    book(0, "call_centre")
    book(1)  # a desk booking: not CRM work
    old = book(2, "moderation")
    Appointment.objects.filter(pk=old.pk).update(
        created_at=datetime.combine(date(2026, 12, 1), time(10, 0), tzinfo=CAIRO)
    )

    summary = world["mi"].get(f"{TODAY}?branch={world['MI']}").json()
    assert summary["date"] == today_in_cairo().isoformat()
    assert summary["bookings"] == {"count": 1, "call_centre": 1, "moderation": 0}


def test_a_contact_cannot_point_at_another_patients_visit(world, make_user):
    doctor = make_user("doctor", ["MI"])
    start = timezone.now() + timedelta(hours=3)
    appt = Appointment.objects.create(
        branch_id=world["MI"],
        patient_id=world["other_patient"],
        doctor=doctor,
        start=start,
        end=start + timedelta(minutes=30),
    )
    refused = world["mi"].post(
        URL, body(world, outcome="booking", appointment=appt.pk), format="json"
    )
    assert refused.status_code == 400, refused.json()
    assert refused.json()["error"]["code"] == "crm_appointment_patient"


def test_a_complaint_is_handled_once_and_closed_once(world, make_user):
    boss = _grant(make_user("branch_manager", ["MI"]), P.CRM_COMPLAINT_MANAGE)
    client = logged_in_client(boss)
    made = client.post(
        "/api/v1/crm/complaints/",
        {
            "patient": world["patient"],
            "channel": "call",
            "subject": "استنى كتير",
            "branch": world["MI"],
        },
        format="json",
    ).json()

    early = client.post(f"/api/v1/crm/complaints/{made['id']}/close/", format="json")
    assert early.json()["error"]["code"] == "crm_complaint_not_handled"

    first = client.post(
        f"/api/v1/crm/complaints/{made['id']}/handle/", {"resolution": "اتصلنا بيها"}, format="json"
    )
    assert first.status_code == 200, first.json()
    assert first.json()["status"] == "handled"

    second = client.post(
        f"/api/v1/crm/complaints/{made['id']}/handle/", {"resolution": "حاجة تانية"}, format="json"
    )
    assert second.json()["error"]["code"] == "crm_complaint_closed"

    closed = client.post(f"/api/v1/crm/complaints/{made['id']}/close/", format="json")
    assert closed.status_code == 200, closed.json()
    assert closed.json()["status"] == "closed"
