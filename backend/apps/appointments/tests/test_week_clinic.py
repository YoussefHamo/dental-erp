"""The week editor is the only writer of the clinic a doctor's day sits in.

The reviewer's block on 22e2dce: a clinic FK that only ever came from the migration. The product
could not put a doctor on a named clinic, and saving a week wiped the link that was there, so the
doctor and their patients fell off their counter with no message. These are the probes for that, and
for the extra shift that used to vanish from every counter on its date.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from apps.appointments.models import Clinic, Counter, CounterClinic, DoctorException, DoctorHours
from apps.appointments.tests.helpers import MONDAY, book_body, new_patient
from apps.core.models import Branch
from apps.patients.tests.helpers import client_for


@pytest.fixture
def branch(seeded):
    return Branch.objects.get(code="MI")


def clinic(branch, name, sort=1):
    return Clinic.objects.create(branch=branch, name_ar=name, sort_order=sort)


def counter(branch, name, *clinics):
    row = Counter.objects.create(branch=branch, name_ar=name)
    for position, one in enumerate(clinics):
        CounterClinic.objects.create(counter=row, clinic=one, position=position)
    return row


def week_body(*rows):
    """The body the editor sends: a day, and the clinic the person picked by name."""
    return {
        "days": [
            {
                "weekday": row["weekday"],
                "start_time": row.get("start", "09:00"),
                "end_time": row.get("end", "21:00"),
                "break_start": None,
                "break_end": None,
                "clinic": row["clinic"],
            }
            for row in rows
        ]
    }


def put_week(client, branch, doctor, body):
    return client.put(
        f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/", body, format="json"
    )


def schedule(client, branch, counter=None, day=MONDAY):
    url = f"/api/v1/schedule/?date={day.isoformat()}&branch={branch.pk}"
    if counter is not None:
        url += f"&counter={counter}"
    response = client.get(url)
    assert response.status_code == 200, response.content
    return response.json()


def put_back_untouched(client, branch, doctor, day=MONDAY):
    """GET the week and PUT it back exactly as the screen would, without touching a thing."""
    got = client.get(f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/")
    assert got.status_code == 200, got.content
    days = got.json()["days"]
    return put_week(
        client,
        branch,
        doctor,
        {
            "days": [
                {
                    "weekday": row["weekday"],
                    "start_time": row["start_time"],
                    "end_time": row["end_time"],
                    "break_start": row["break_start"],
                    "break_end": row["break_end"],
                    "clinic": row["clinic"],
                }
                for row in days
            ]
        },
    )


# --- the writer --------------------------------------------------------------


def test_the_week_saves_the_clinic_by_its_id_and_the_day_view_shows_its_name(
    make_user, branch, seeded
):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    saved = put_week(
        owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": pedo.pk})
    )
    assert saved.status_code == 200, saved.content
    row = DoctorHours.objects.get(doctor=doctor, branch=branch, weekday=MONDAY.weekday())
    assert row.clinic_id == pedo.pk
    assert saved.json()["days"][0]["clinic"] == pedo.pk
    assert saved.json()["days"][0]["clinic_name"] == "عيادة 1 بيدو"

    data = schedule(owner, branch)
    assert data["doctors"][0]["hours"]["clinic_name"] == "عيادة 1 بيدو"


def test_saving_an_untouched_week_keeps_every_counter_and_its_appointments(
    make_user, branch, seeded
):
    """The exact regression the reviewer found: save a week without touching it and lose the link."""
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    pedo_counter = counter(branch, "كونتر بيدو", pedo)
    adults_counter = counter(branch, "كونتر 1", adults)
    in_pedo = make_user("doctor", ["MI"])
    in_adults = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    for index, (doctor, one) in enumerate(((in_pedo, pedo), (in_adults, adults))):
        made = put_week(owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": one.pk}))
        assert made.status_code == 200, made.content
        patient = new_patient(make_user, phone_raw=f"0100 274 91{index:02d}")
        booked = owner.post(
            "/api/v1/appointments/", book_body(patient, doctor, day=MONDAY, hh=10), format="json"
        )
        assert booked.status_code == 201, booked.content

    before = schedule(owner, branch, counter=pedo_counter.pk)
    assert [d["id"] for d in before["doctors"]] == [in_pedo.pk]
    assert [a["doctor"]["id"] for a in before["appointments"]] == [in_pedo.pk]

    # Saved again, exactly as the screen sent it: nothing typed, nothing picked.
    again = put_back_untouched(owner, branch, in_pedo)
    assert again.status_code == 200, again.content
    assert DoctorHours.objects.get(
        doctor=in_pedo, branch=branch, weekday=MONDAY.weekday()
    ).clinic_id == pedo.pk

    after = schedule(owner, branch, counter=pedo_counter.pk)
    assert [d["id"] for d in after["doctors"]] == [in_pedo.pk]
    assert [a["doctor"]["id"] for a in after["appointments"]] == [in_pedo.pk]
    other = schedule(owner, branch, counter=adults_counter.pk)
    assert [d["id"] for d in other["doctors"]] == [in_adults.pk]


def test_moving_a_doctor_to_another_clinic_takes_them_off_the_first_counter(
    make_user, branch, seeded
):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    pedo_counter = counter(branch, "كونتر بيدو", pedo)
    adults_counter = counter(branch, "كونتر 1", adults)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    put_week(owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": pedo.pk}))
    put_week(owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": adults.pk}))

    assert schedule(owner, branch, counter=pedo_counter.pk)["doctors"] == []
    assert [d["id"] for d in schedule(owner, branch, counter=adults_counter.pk)["doctors"]] == [
        doctor.pk
    ]


def test_a_week_that_names_another_branch_s_clinic_is_refused(make_user, branch, seeded):
    other = Branch.objects.get(code="SM")
    theirs = clinic(other, "عيادة 1", 1)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    refused = put_week(
        owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": theirs.pk})
    )
    assert refused.status_code == 400, refused.content
    assert refused.json()["error"]["code"] == "clinic_not_in_branch"
    assert not DoctorHours.objects.filter(doctor=doctor).exists()


def test_a_week_that_names_a_deleted_clinic_is_refused(make_user, branch, seeded):
    gone = clinic(branch, "عيادة 1 بيدو", 1)
    gone.is_deleted = True
    gone.save(update_fields=["is_deleted"])
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    refused = put_week(
        owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": gone.pk})
    )
    assert refused.status_code == 400, refused.content
    assert refused.json()["error"]["code"] == "clinic_not_in_branch"


def test_a_day_saved_the_old_way_still_reads_by_its_number(make_user, branch, seeded):
    """A branch that has not named its clinics yet keeps the number label it always had."""
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    saved = owner.put(
        f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/",
        {
            "days": [
                {
                    "weekday": MONDAY.weekday(),
                    "start_time": "09:00",
                    "end_time": "21:00",
                    "clinic_number": 5,
                }
            ]
        },
        format="json",
    )
    assert saved.status_code == 200, saved.content
    assert saved.json()["days"][0]["clinic"] is None
    data = schedule(owner, branch)
    hours = data["doctors"][0]["hours"]
    assert hours["clinic_number"] == 5 and hours["clinic_name"] is None


# --- the extra shift ---------------------------------------------------------


def test_an_extra_shift_carries_its_clinic_and_stays_on_the_counter(make_user, branch, seeded):
    """A doctor on an extra shift used to vanish from every counter that day."""
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    adults = clinic(branch, "عيادة 5 كبار", 5)
    adults_counter = counter(branch, "كونتر 1", adults)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    extra_day = date(2026, 12, 8)  # a Tuesday this doctor does not usually work
    made = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/exceptions/",
        {
            "date": extra_day.isoformat(),
            "day_off": False,
            "start_time": "10:00",
            "end_time": "14:00",
            "clinic": adults.pk,
        },
        format="json",
    )
    assert made.status_code == 201, made.content
    assert made.json()["clinic_name"] == "عيادة 5 كبار"
    assert DoctorException.objects.get(pk=made.json()["id"]).clinic_id == adults.pk

    data = schedule(owner, branch, counter=adults_counter.pk, day=extra_day)
    assert [d["id"] for d in data["doctors"]] == [doctor.pk]
    assert data["doctors"][0]["hours"]["clinic_name"] == "عيادة 5 كبار"


def test_an_extra_shift_with_no_clinic_falls_back_to_the_usual_one(make_user, branch, seeded):
    """An exception saved before exceptions carried a clinic keeps the doctor where they sit."""
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    pedo_counter = counter(branch, "كونتر بيدو", pedo)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    put_week(owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": pedo.pk}))
    made = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/exceptions/",
        {
            "date": MONDAY.isoformat(),
            "day_off": False,
            "start_time": "12:00",
            "end_time": "16:00",
        },
        format="json",
    )
    assert made.status_code == 201, made.content
    assert made.json()["clinic"] is None
    data = schedule(owner, branch, counter=pedo_counter.pk)
    assert [d["id"] for d in data["doctors"]] == [doctor.pk]


def test_a_day_off_carries_no_clinic(make_user, branch, seeded):
    pedo = clinic(branch, "عيادة 1 بيدو", 1)
    doctor = make_user("doctor", ["MI"])
    owner = client_for(make_user, "owner", ["MI"])
    put_week(owner, branch, doctor, week_body({"weekday": MONDAY.weekday(), "clinic": pedo.pk}))
    made = owner.post(
        f"/api/v1/settings/branches/{branch.pk}/doctors/{doctor.pk}/exceptions/",
        {"date": MONDAY.isoformat(), "day_off": True, "clinic": pedo.pk},
        format="json",
    )
    assert made.status_code == 201, made.content
    assert made.json()["clinic"] is None
    assert DoctorException.objects.get(pk=made.json()["id"]).clinic_id is None
