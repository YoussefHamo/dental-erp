import pytest

from apps.appointments.models import AppointmentSlot, WaitlistEntry
from apps.appointments.tests.helpers import MONDAY, URL, book_body, give_hours, new_patient
from apps.core.models import AuditLog
from apps.patients.tests.helpers import client_for


@pytest.fixture
def world(make_user):
    doctor = make_user("doctor", ["MI"])
    give_hours(doctor)
    reception = client_for(make_user)
    patient = new_patient(make_user)
    appt = reception.post(URL, book_body(patient, doctor), format="json").json()["id"]
    return {
        "doctor": doctor,
        "reception": reception,
        "patient": patient,
        "appt": appt,
        "mk": make_user,
    }


def status(client, appt, to):
    return client.post(f"{URL}{appt}/status/", {"status": to}, format="json")


def test_reception_walks_booked_confirmed_arrived(world):
    for to in ("confirmed", "arrived"):
        assert status(world["reception"], world["appt"], to).json()["status"] == to
    assert AuditLog.objects.filter(object_type="appointment", action="update").count() == 2


def test_reception_cannot_start_or_finish_the_visit(world):
    status(world["reception"], world["appt"], "arrived")
    r = status(world["reception"], world["appt"], "progress")
    assert r.status_code == 403 and r.json()["error"]["code"] == "clinical_status_only"


def test_invalid_transition_is_409(world):
    r = status(world["reception"], world["appt"], "done")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"


@pytest.mark.parametrize("to", ["cancelled", "noshow"])
def test_releasing_statuses_free_the_slots(world, to):
    assert status(world["reception"], world["appt"], to).status_code == 200
    assert AppointmentSlot.objects.count() == 0
    again = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"]), format="json"
    )
    assert again.status_code == 201


def postpone(world, **over):
    from apps.appointments.tests.helpers import iso

    body = {"start": iso(MONDAY, 15), "end": iso(MONDAY, 15, 30)}
    body.update(over)
    return world["reception"].post(f"{URL}{world['appt']}/postpone/", body, format="json")


def test_postpone_marks_the_old_visit_and_books_the_replacement_together(world):
    r = postpone(world)
    assert r.status_code == 201, r.json()
    assert r.json()["postponed"]["status"] == "postponed"
    assert r.json()["replacement"]["status"] == "booked"
    assert AppointmentSlot.objects.filter(appointment_id=r.json()["replacement"]["id"]).count() == 2
    assert not AppointmentSlot.objects.filter(appointment_id=world["appt"]).exists()


def test_postpone_into_a_taken_or_closed_slot_changes_nothing(world):
    from apps.appointments.tests.helpers import iso

    world["reception"].post(URL, book_body(world["patient"], world["doctor"], hh=15), format="json")
    assert postpone(world).status_code == 409
    assert postpone(world, start=iso(MONDAY, 18), end=iso(MONDAY, 18, 30)).status_code == 409
    assert world["reception"].get(f"{URL}{world['appt']}/").json()["status"] == "booked"
    assert AppointmentSlot.objects.filter(appointment_id=world["appt"]).count() == 2


def test_postpone_to_the_same_time_is_400_and_status_endpoint_refuses_it(world):
    from apps.appointments.tests.helpers import iso

    assert postpone(world, start=iso(MONDAY, 10), end=iso(MONDAY, 10, 30)).status_code == 400
    r = status(world["reception"], world["appt"], "postponed")
    assert r.status_code == 400 and r.json()["error"]["code"] == "postpone_needs_new_slot"


def test_a_finished_visit_cannot_be_postponed(world):
    status(world["reception"], world["appt"], "cancelled")
    assert postpone(world).status_code == 409


def test_a_doctor_does_the_clinical_steps_and_done_is_final(world):
    status(world["reception"], world["appt"], "arrived")
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(world["doctor"])
    assert status(c, world["appt"], "progress").status_code == 200
    assert status(c, world["appt"], "done").status_code == 200
    assert status(c, world["appt"], "cancelled").status_code == 403
    assert (
        status(c, world["appt"], "confirmed").status_code == 403
    )  # a doctor does not manage bookings


def test_doctor_sees_only_own_schedule_and_cannot_book(world):
    from rest_framework.test import APIClient

    other = world["mk"]("doctor", ["MI"])
    give_hours(other)
    world["reception"].post(URL, book_body(world["patient"], other, hh=11), format="json")
    c = APIClient()
    c.force_authenticate(world["doctor"])
    day = c.get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert [a["doctor"]["id"] for a in day["appointments"]] == [world["doctor"].pk]
    assert [d["id"] for d in day["doctors"]] == [world["doctor"].pk]
    assert day["waiting"] == []
    assert (
        c.post(URL, book_body(world["patient"], world["doctor"], hh=12), format="json").status_code
        == 403
    )


def test_other_branch_reception_gets_404_and_cannot_book_for_the_patient(world):
    from rest_framework.test import APIClient

    from apps.core.models import Branch

    sm = world["mk"]("reception", ["SM"])
    c = APIClient()
    c.force_authenticate(sm)
    assert c.get(f"{URL}{world['appt']}/").status_code == 404
    assert status(c, world["appt"], "confirmed").status_code == 404
    assert (
        c.post(URL, book_body(world["patient"], world["doctor"], hh=12), format="json").status_code
        == 404
    )
    mi = Branch.objects.get(code="MI").pk
    assert c.get(f"/api/v1/schedule/?date={MONDAY}&branch={mi}").status_code == 404


def test_owner_sees_every_branch(world):
    from rest_framework.test import APIClient

    from apps.core.models import Branch

    c = APIClient()
    c.force_authenticate(world["mk"]("owner", []))
    mi = Branch.objects.get(code="MI").pk
    day = c.get(f"/api/v1/schedule/?date={MONDAY}&branch={mi}").json()
    assert len(day["appointments"]) == 1


def test_anonymous_refused(client):
    assert client.get(f"/api/v1/schedule/?date={MONDAY}").status_code in (401, 403)


# --- waitlist ---------------------------------------------------------------------------------
def wl(world, patient=None, **over):
    body = {"patient": patient or world["patient"], "date": str(MONDAY), "note": "أي وقت"}
    body.update(over)
    return world["reception"].post("/api/v1/waitlist/", body, format="json")


def test_waitlist_orders_by_entry_time_and_counts_people(world, make_user):
    p2 = new_patient(
        make_user, full_name="هبه محمود علي", phone_raw="0111 222 3344", birth_date="1990-05-05"
    )
    assert wl(world).json()["position"] == 1
    assert wl(world, patient=p2).json()["position"] == 2
    day = world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert day["waiting_count"] == 2
    assert [w["position"] for w in day["waiting"]] == [1, 2]


def test_same_patient_twice_on_one_day_is_409(world):
    assert wl(world).status_code == 201
    r = wl(world)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_waiting"


def test_promote_creates_the_booking_and_drops_the_entry_from_the_count(world):
    entry = wl(world).json()["id"]
    body = book_body(world["patient"], world["doctor"], hh=15)
    r = world["reception"].post(
        f"/api/v1/waitlist/{entry}/promote/",
        {k: body[k] for k in ("doctor", "start", "end", "reason")},
        format="json",
    )
    assert r.status_code == 201, r.json()
    day = world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert day["waiting_count"] == 0 and len(day["appointments"]) == 2
    assert WaitlistEntry.objects.get(pk=entry).appointment_id == r.json()["id"]


def test_failed_promotion_keeps_the_person_waiting(world):
    entry = wl(world).json()["id"]
    body = book_body(world["patient"], world["doctor"])  # same slot as the existing booking
    r = world["reception"].post(
        f"/api/v1/waitlist/{entry}/promote/",
        {k: body[k] for k in ("doctor", "start", "end", "reason")},
        format="json",
    )
    assert r.status_code == 409
    assert WaitlistEntry.objects.get(pk=entry).status == "waiting"


def test_promote_to_another_day_is_400(world):
    from datetime import timedelta

    entry = wl(world).json()["id"]
    body = book_body(world["patient"], world["doctor"], day=MONDAY + timedelta(days=1))
    r = world["reception"].post(
        f"/api/v1/waitlist/{entry}/promote/",
        {k: body[k] for k in ("doctor", "start", "end", "reason")},
        format="json",
    )
    assert r.status_code == 400


def test_remove_then_entry_is_gone_and_other_branch_gets_404(world):
    from rest_framework.test import APIClient

    entry = wl(world).json()["id"]
    sm = APIClient()
    sm.force_authenticate(world["mk"]("reception", ["SM"]))
    assert sm.delete(f"/api/v1/waitlist/{entry}/").status_code == 404
    assert world["reception"].delete(f"/api/v1/waitlist/{entry}/").status_code == 204
    day = world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert day["waiting_count"] == 0


# --- a booking closes the patient's waiting entry for that day ----------------------------------
def test_booking_a_waiting_patient_removes_them_from_the_queue(world):
    entry = wl(world).json()["id"]
    r = world["reception"].post(
        URL, book_body(world["patient"], world["doctor"], hh=15), format="json"
    )
    assert r.status_code == 201
    e = WaitlistEntry.objects.get(pk=entry)
    assert e.status == "booked" and e.appointment_id == r.json()["id"]
    day = world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert day["waiting_count"] == 0 and day["waiting"] == []
    assert AuditLog.objects.filter(object_type="waitlist_entry", action="update").count() == 1


def test_booking_for_another_day_leaves_the_waiting_entry_alone(world):
    from datetime import timedelta

    entry = wl(world).json()["id"]
    r = world["reception"].post(
        URL,
        book_body(world["patient"], world["doctor"], day=MONDAY + timedelta(days=1)),
        format="json",
    )
    assert r.status_code == 201
    assert WaitlistEntry.objects.get(pk=entry).status == "waiting"
    day = world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()
    assert day["waiting_count"] == 1


def test_booking_a_different_patient_leaves_the_queue_alone(world, make_user):
    p2 = new_patient(
        make_user, full_name="هبه محمود علي", phone_raw="0111 222 3344", birth_date="1990-05-05"
    )
    entry = wl(world).json()["id"]
    assert (
        world["reception"]
        .post(URL, book_body(p2, world["doctor"], hh=15), format="json")
        .status_code
        == 201
    )
    assert WaitlistEntry.objects.get(pk=entry).status == "waiting"


# --- un-postponing never leaves two live visits -------------------------------------------------
def test_unpostpone_is_refused_while_the_replacement_is_live(world):
    r = postpone(world)
    assert r.status_code == 201
    back = status(world["reception"], world["appt"], "booked")
    assert back.status_code == 409 and back.json()["error"]["code"] == "replacement_is_live"
    assert world["reception"].get(f"{URL}{world['appt']}/").json()["status"] == "postponed"
    assert AppointmentSlot.objects.filter(appointment_id=world["appt"]).count() == 0


def test_unpostpone_works_once_the_replacement_is_cancelled(world):
    new_id = postpone(world).json()["replacement"]["id"]
    assert status(world["reception"], new_id, "cancelled").status_code == 200
    back = status(world["reception"], world["appt"], "booked")
    assert back.status_code == 200 and back.json()["status"] == "booked"
    live = [
        a
        for a in world["reception"].get(f"/api/v1/schedule/?date={MONDAY}").json()["appointments"]
        if a["status"] in ("booked", "confirmed", "arrived", "progress")
    ]
    assert [a["id"] for a in live] == [world["appt"]]


def test_unpostpone_is_refused_when_the_replacement_was_attended(world):
    new_id = postpone(world).json()["replacement"]["id"]
    from apps.appointments.models import Appointment

    Appointment.objects.filter(pk=new_id).update(status="done")
    back = status(world["reception"], world["appt"], "booked")
    assert back.status_code == 409 and back.json()["error"]["code"] == "replacement_is_live"


def test_schedule_query_is_validated(world):
    assert world["reception"].get("/api/v1/schedule/?date=nonsense").status_code == 400
    assert world["reception"].get("/api/v1/schedule/").status_code == 400


def test_patient_file_lists_visits_newest_first_inside_scope(world):
    from rest_framework.test import APIClient

    other = world["mk"]("doctor", ["MI"])
    give_hours(other)
    world["reception"].post(URL, book_body(world["patient"], other, hh=11), format="json")
    url = f"/api/v1/patients/{world['patient']}/appointments/"
    page = world["reception"].get(url).json()
    assert page["count"] == 2 and page["limit"] == 200
    starts = [a["start"] for a in page["results"]]
    assert starts == sorted(starts, reverse=True)
    # A doctor sees only their own visits with this patient.
    d = APIClient()
    d.force_authenticate(world["doctor"])
    mine = d.get(url).json()
    assert mine["count"] == 1 and mine["results"][0]["doctor"]["id"] == world["doctor"].pk
    # Another branch's reception: 404, not an empty list. Anonymous: refused.
    sm = APIClient()
    sm.force_authenticate(world["mk"]("reception", ["SM"]))
    assert sm.get(url).status_code == 404
    assert APIClient().get(url).status_code in (401, 403)
    # Someone without appointments.read gets 403.
    acct = APIClient()
    acct.force_authenticate(world["mk"]("accountant", ["MI"]))
    assert acct.get(url).status_code == 403
