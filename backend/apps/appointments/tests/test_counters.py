"""Counters: the settings side, the shift they are chosen on, and the day view they open.

The rule that matters most here is the one Youssef was explicit about: a counter organises the
screen and never restricts a booking. Nothing in this file should ever refuse a booking because of
the counter the person is sitting at.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from apps.appointments.models import Clinic, Counter, CounterClinic, DoctorHours
from apps.billing.models import Shift
from apps.core.models import Branch
from apps.patients.tests.helpers import client_for, logged_in_client

TODAY = date(2026, 12, 6)  # a Sunday, the demo day


@pytest.fixture
def branch(seeded):
    return Branch.objects.get(code="MI")


@pytest.fixture
def owner(make_user):
    return client_for(make_user, "owner", ["MI"])


def clinic(branch, name, sort=1):
    return Clinic.objects.create(branch=branch, name_ar=name, sort_order=sort)


def working(doctor, branch, clinic_row, weekday=None):
    if weekday is None:
        weekday = TODAY.weekday()
    return DoctorHours.objects.create(
        doctor=doctor,
        branch=branch,
        weekday=weekday,
        start_time=time(9, 0),
        end_time=time(21, 0),
        clinic_number=clinic_row.sort_order,
        clinic=clinic_row,
    )


def schedule(client, branch, counter=None, day=TODAY):
    url = f"/api/v1/schedule/?date={day.isoformat()}&branch={branch.pk}"
    if counter is not None:
        url += f"&counter={counter}"
    response = client.get(url)
    assert response.status_code == 200, response.content
    return response.json()


# --- the settings side -------------------------------------------------------


def test_a_clinic_is_created_renamed_and_listed_by_name(branch, owner):
    made = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/clinics/",
        {"name": "عيادة 1 بيدو"},
        format="json",
    )
    assert made.status_code == 201
    clinic_id = made.json()["id"]
    renamed = owner.patch(
        f"/api/v1/settings/clinics/{clinic_id}/",
        {"name": "عيادة 1 أطفال"},
        format="json",
    )
    assert renamed.status_code == 200 and renamed.json()["name"] == "عيادة 1 أطفال"
    listed = owner.get(f"/api/v1/settings/branches/{branch.pk}/clinics/").json()
    assert [c["name"] for c in listed] == ["عيادة 1 أطفال"]


def test_two_clinics_can_share_a_number_because_the_name_is_the_identity(branch, owner):
    clinic(branch, "عيادة 1 بيدو", 1)
    second = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/clinics/",
        {"name": "عيادة 1 كبار"},
        format="json",
    )
    assert second.status_code == 201
    assert Clinic.objects.filter(branch=branch).count() == 2


def test_the_same_clinic_name_twice_in_one_branch_is_refused(branch, owner):
    clinic(branch, "عيادة 1 بيدو", 1)
    again = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/clinics/",
        {"name": "عيادة 1 بيدو"},
        format="json",
    )
    assert again.status_code == 400 and again.json()["error"]["code"] == "clinic_name_taken"


def test_deleting_a_clinic_a_doctor_works_in_is_refused_and_says_who(branch, owner, make_user):
    row = clinic(branch, "عيادة 3", 3)
    doctor = make_user("doctor", ["MI"])
    working(doctor, branch, row)
    refused = owner.delete(f"/api/v1/settings/clinics/{row.pk}/")
    assert refused.status_code == 409
    body = refused.json()["error"]
    assert body["code"] == "clinic_in_use"
    # The message has to name the doctor, or a manager reads it as the system being broken.
    assert doctor.full_name in body["message"]
    assert Clinic.objects.filter(pk=row.pk).exists()


def test_a_soft_deleted_week_still_blocks_the_delete(branch, owner, make_user):
    row = clinic(branch, "عيادة 4", 4)
    doctor = make_user("doctor", ["MI"])
    working(doctor, branch, row).delete()
    refused = owner.delete(f"/api/v1/settings/clinics/{row.pk}/")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "clinic_in_use"


def test_a_clinic_nothing_points_at_is_deleted_and_leaves_its_counters(branch, owner):
    row = clinic(branch, "عيادة 9", 9)
    counter = Counter.objects.create(branch=branch, name_ar="كونتر 3")
    CounterClinic.objects.create(counter=counter, clinic=row, position=0)
    assert owner.delete(f"/api/v1/settings/clinics/{row.pk}/").status_code == 204
    assert not Clinic.objects.filter(pk=row.pk).exists()
    assert CounterClinic.objects.filter(clinic_id=row.pk).count() == 0
    assert Counter.objects.filter(pk=counter.pk).exists()


def test_a_counter_is_created_with_its_clinics_and_keeps_their_order(branch, owner):
    one = clinic(branch, "عيادة 1 بيدو", 1)
    two = clinic(branch, "عيادة 2 بيدو", 2)
    made = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر بيدو", "clinic_ids": [two.pk, one.pk]},
        format="json",
    )
    assert made.status_code == 201
    assert made.json()["clinic_ids"] == [two.pk, one.pk]


def test_one_clinic_can_sit_in_two_counters(branch, owner):
    one = clinic(branch, "عيادة 1 بيدو", 1)
    two = clinic(branch, "عيادة 2 بيدو", 2)
    pedo = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر بيدو", "clinic_ids": [one.pk, two.pk]},
        format="json",
    ).json()
    first = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 1", "clinic_ids": [one.pk]},
        format="json",
    ).json()
    assert set(pedo["clinic_ids"]) & set(first["clinic_ids"]) == {one.pk}
    assert Clinic.objects.filter(pk=one.pk).count() == 1


def test_a_counter_takes_its_clinics_again_and_drops_the_rest(branch, owner):
    one = clinic(branch, "عيادة 1", 1)
    two = clinic(branch, "عيادة 2", 2)
    counter = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 1", "clinic_ids": [one.pk, two.pk]},
        format="json",
    ).json()
    after = owner.put(
        f"/api/v1/settings/counters/{counter['id']}/clinics/",
        {"clinic_ids": [two.pk]},
        format="json",
    )
    assert after.status_code == 200 and after.json()["clinic_ids"] == [two.pk]


def test_a_counter_cannot_take_another_branch_s_clinic(branch, owner, seeded):
    other = Branch.objects.get(code="SM")
    theirs = clinic(other, "عيادة 1", 1)
    counter = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 1", "clinic_ids": []},
        format="json",
    )
    assert counter.status_code == 201
    refused = owner.put(
        f"/api/v1/settings/counters/{counter.json()['id']}/clinics/",
        {"clinic_ids": [theirs.pk]},
        format="json",
    )
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "clinic_not_in_branch"


def test_counters_are_reordered_and_every_one_has_to_be_in_the_list(branch, owner):
    first = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 1", "clinic_ids": []},
        format="json",
    ).json()
    second = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 2", "clinic_ids": []},
        format="json",
    ).json()
    order = owner.put(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"counter_ids": [second["id"], first["id"]]},
        format="json",
    )
    assert order.status_code == 200
    assert [c["name"] for c in order.json()] == ["كونتر 2", "كونتر 1"]
    short = owner.put(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"counter_ids": [first["id"]]},
        format="json",
    )
    assert short.status_code == 400 and short.json()["error"]["code"] == "counter_order_incomplete"


def test_deleting_a_counter_keeps_its_clinics(branch, owner):
    one = clinic(branch, "عيادة 1", 1)
    counter = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/counters/",
        {"name": "كونتر 1", "clinic_ids": [one.pk]},
        format="json",
    ).json()
    assert owner.delete(f"/api/v1/settings/counters/{counter['id']}/").status_code == 204
    assert Clinic.objects.filter(pk=one.pk).exists()
    assert Counter.objects.count() == 0


def test_another_branch_s_counter_is_not_found(make_user, branch, seeded):
    other = Branch.objects.get(code="SM")
    theirs = Counter.objects.create(branch=other, name_ar="كونتر 1")
    manager = client_for(make_user, "branch_manager", ["MI"])
    assert (
        manager.patch(
            f"/api/v1/settings/counters/{theirs.pk}/", {"name": "x"}, format="json"
        ).status_code
        == 404
    )


# --- the shift ---------------------------------------------------------------


def test_a_shift_records_the_counter_it_was_opened_on(make_user, branch, seeded):
    counter = Counter.objects.create(branch=branch, name_ar="كونتر 1")
    reception = make_user("reception", ["MI"])
    client = logged_in_client(reception)
    opened = client.post(
        "/api/v1/shifts/",
        {"branch": branch.pk, "opening_float": "0", "counter": counter.pk},
        format="json",
    )
    assert opened.status_code == 201, opened.content
    assert opened.json()["counter"] == {"id": counter.pk, "name": "كونتر 1"}
    assert Shift.objects.get(user=reception, closed_at__isnull=True).counter_id == counter.pk


def test_a_shift_can_be_opened_without_a_counter(make_user, branch, seeded):
    client = logged_in_client(make_user("reception", ["MI"]))
    opened = client.post(
        "/api/v1/shifts/", {"branch": branch.pk, "opening_float": "0"}, format="json"
    )
    assert opened.status_code == 201 and opened.json()["counter"] is None


def test_a_shift_cannot_be_opened_on_another_branch_s_counter(make_user, branch, seeded):
    other = Branch.objects.get(code="SM")
    theirs = Counter.objects.create(branch=other, name_ar="كونتر 1")
    client = logged_in_client(make_user("reception", ["MI"]))
    refused = client.post(
        "/api/v1/shifts/",
        {"branch": branch.pk, "opening_float": "0", "counter": theirs.pk},
        format="json",
    )
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "counter_not_in_branch"


# --- the day view ------------------------------------------------------------


def test_a_branch_with_no_counters_gets_the_day_view_it_always_had(make_user, branch, seeded):
    doctor = make_user("doctor", ["MI"])
    one = clinic(branch, "عيادة 1", 1)
    working(doctor, branch, one)
    data = schedule(logged_in_client(make_user("reception", ["MI"])), branch)
    assert data["counter"] is None
    assert data["counters"] == []
    assert [d["id"] for d in data["doctors"]] == [doctor.pk]


def test_the_day_view_opens_on_the_counter_of_the_open_shift(make_user, branch, seeded):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    working(in_pedo, branch, pedo)
    working(in_adults, branch, adults)
    counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    CounterClinic.objects.create(counter=counter, clinic=pedo, position=0)
    reception = make_user("reception", ["MI"])
    Shift.objects.create(
        branch=branch, user=reception, opened_at="2026-12-06T06:00:00Z", counter=counter
    )
    data = schedule(logged_in_client(reception), branch)
    assert data["counter"] == {"id": counter.pk, "name": "كونتر بيدو"}
    assert data["my_counter_id"] == counter.pk
    assert [d["id"] for d in data["doctors"]] == [in_pedo.pk]


def test_switching_to_all_shows_the_whole_branch_and_leaves_the_shift_alone(
    make_user, branch, seeded
):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    working(in_pedo, branch, pedo)
    working(in_adults, branch, adults)
    counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    CounterClinic.objects.create(counter=counter, clinic=pedo, position=0)
    reception = make_user("reception", ["MI"])
    shift = Shift.objects.create(
        branch=branch, user=reception, opened_at="2026-12-06T06:00:00Z", counter=counter
    )
    client = logged_in_client(reception)
    everything = schedule(client, branch, counter="all")
    assert everything["counter"] is None
    assert {d["id"] for d in everything["doctors"]} == {in_pedo.pk, in_adults.pk}
    shift.refresh_from_db()
    assert shift.counter_id == counter.pk


def test_a_counter_that_does_not_exist_opens_the_whole_branch(make_user, branch, seeded):
    """A saved link to a counter that is gone is a day view, not an error banner."""
    doctor = make_user("doctor", ["MI"])
    one = clinic(branch, "عيادة 1", 1)
    working(doctor, branch, one)
    client = logged_in_client(make_user("reception", ["MI"]))
    for raw in ("999", "abc"):
        data = schedule(client, branch, counter=raw)
        assert data["counter"] is None
        assert [d["id"] for d in data["doctors"]] == [doctor.pk]


def test_a_deleted_counter_opens_the_whole_branch(make_user, branch, seeded):
    doctor = make_user("doctor", ["MI"])
    one = clinic(branch, "عيادة 1", 1)
    working(doctor, branch, one)
    gone = Counter.objects.create(branch=branch, name_ar="كونتر 1")
    CounterClinic.objects.create(counter=gone, clinic=one, position=0)
    Counter.objects.filter(pk=gone.pk).update(is_deleted=True)
    client = logged_in_client(make_user("reception", ["MI"]))
    data = schedule(client, branch, counter=gone.pk)
    assert data["counter"] is None
    assert [d["id"] for d in data["doctors"]] == [doctor.pk]


def test_a_manager_defaults_to_every_clinic(make_user, branch, seeded):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    working(in_pedo, branch, pedo)
    working(in_adults, branch, adults)
    counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    CounterClinic.objects.create(counter=counter, clinic=pedo, position=0)
    manager = make_user("branch_manager", ["MI"])
    Shift.objects.create(
        branch=branch, user=manager, opened_at="2026-12-06T06:00:00Z", counter=counter
    )
    data = schedule(logged_in_client(manager), branch)
    assert data["counter"] is None
    assert {d["id"] for d in data["doctors"]} == {in_pedo.pk, in_adults.pk}


def test_the_counter_narrows_the_visits_and_their_counts_too(make_user, branch, seeded):
    """A visit in a clinic outside the counter is not in the view, so the counts match."""
    from apps.appointments.tests.helpers import MONDAY, book_body, new_patient

    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    working(in_pedo, branch, pedo, weekday=MONDAY.weekday())
    working(in_adults, branch, adults, weekday=MONDAY.weekday())
    counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    CounterClinic.objects.create(counter=counter, clinic=pedo, position=0)
    owner_client = client_for(make_user, "owner", ["MI"])
    for index, doctor in enumerate((in_pedo, in_adults)):
        patient = new_patient(make_user, phone_raw=f"0100 274 88{index + 20:02d}")
        made = owner_client.post(
            "/api/v1/appointments/", book_body(patient, doctor, day=MONDAY, hh=10), format="json"
        )
        assert made.status_code == 201, made.content
    data = schedule(owner_client, branch, counter=counter.pk, day=MONDAY)
    assert [d["id"] for d in data["doctors"]] == [in_pedo.pk]
    assert len(data["appointments"]) == 1
    assert data["appointments"][0]["doctor"]["id"] == in_pedo.pk


def test_booking_is_never_refused_by_the_counter_a_person_sits_at(make_user, branch, seeded):
    """Youssef was explicit: a counter going idle must not stop the work."""
    from apps.appointments.tests.helpers import MONDAY, book_body, new_patient

    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    working(in_pedo, branch, pedo, weekday=MONDAY.weekday())
    working(in_adults, branch, adults, weekday=MONDAY.weekday())
    counter = Counter.objects.create(branch=branch, name_ar="كونتر بيدو")
    CounterClinic.objects.create(counter=counter, clinic=pedo, position=0)
    reception = make_user("reception", ["MI"])
    Shift.objects.create(
        branch=branch, user=reception, opened_at="2026-12-06T06:00:00Z", counter=counter
    )
    client = logged_in_client(reception)
    patient = new_patient(make_user)
    # Sitting at the pedo counter, booking a clinic that is not in it.
    made = client.post(
        "/api/v1/appointments/", book_body(patient, in_adults, day=MONDAY, hh=10), format="json"
    )
    assert made.status_code == 201, made.content
