from datetime import date, datetime, time, timedelta

from apps.appointments.models import DoctorHours
from apps.appointments.services.schedule import CAIRO
from apps.core.models import Branch
from apps.patients.tests.helpers import client_for, payload

MONDAY = date(2026, 12, 7)  # weekday() == 0
URL = "/api/v1/appointments/"


def when(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=CAIRO)


def iso(day: date, hh: int, mm: int = 0) -> str:
    return when(day, hh, mm).isoformat()


def give_hours(
    doctor, code="MI", *, start=(9, 0), end=(17, 0), brk=((13, 0), (14, 0)), weekdays=range(7)
):
    branch = Branch.objects.get(code=code)
    for wd in weekdays:
        DoctorHours.objects.create(
            doctor=doctor,
            branch=branch,
            weekday=wd,
            start_time=time(*start),
            end_time=time(*end),
            break_start=time(*brk[0]) if brk else None,
            break_end=time(*brk[1]) if brk else None,
            clinic_number=12,
        )


def new_patient(make_user, **over):
    reception = client_for(make_user)
    return reception.post("/api/v1/patients/", payload(**over), format="json").json()["id"]


def book_body(patient, doctor, day=MONDAY, hh=10, mm=0, minutes=30, **over):
    start = when(day, hh, mm)
    body = {
        "patient": patient,
        "doctor": doctor.pk,
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=minutes)).isoformat(),
        "reason": "كشف",
    }
    body.update(over)
    return body
