from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.appointments.models import Appointment, DoctorException, DoctorHours
from apps.appointments.services.schedule import CAIRO
from apps.billing.services.pricing import ensure_billing_row
from apps.core.management.commands._demo_clinics import ensure_demo_clinics
from apps.core.models import Branch, Role, User
from apps.patients.models import Patient

DOCTORS = [("EMP-4001", "د. أحمد سمير", 1), ("EMP-4002", "د. سلمى حسن", 2)]
# (doctor index, start hour, start minute, minutes, reason, status)
DEMO_APPOINTMENTS = [
    (0, 9, 0, 30, "كشف", "done"),
    (0, 10, 0, 45, "حشو عصب", "progress"),
    (0, 11, 30, 30, "تنظيف جير", "arrived"),
    (0, 12, 0, 60, "تركيب تاج", "confirmed"),
    (0, 15, 0, 30, "متابعة", "booked"),
    (1, 9, 30, 30, "كشف", "confirmed"),
    (1, 10, 30, 60, "تقويم", "booked"),
    (1, 12, 30, 30, "خلع", "noshow"),
    (1, 15, 30, 45, "حشو", "postponed"),
]


class Command(BaseCommand):
    help = (
        "Create local demo doctors, working hours and a day of appointments (never in production)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--date", help="YYYY-MM-DD, default today")

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError("Set DEMO_USERS_ENABLED=1 (never in production).")
        day = date.fromisoformat(options["date"]) if options.get("date") else date.today()
        branch = Branch.objects.get(code="MI")
        # The branch's clinics and counters, so the day view opens on doctors in a counter instead
        # of on nothing (a fresh database has no clinics until someone names them).
        clinics = ensure_demo_clinics(branch)
        # A doctor's clinic must exist in the branch, or the settings screen cannot save his week.
        docs = []
        for emp, name, clinic in DOCTORS:
            doctor, created = User.objects.get_or_create(
                employee_id=emp,
                defaults={"full_name": name, "role": Role.objects.get(code="doctor")},
            )
            if created:
                doctor.set_unusable_password()
                doctor.save()
            doctor.branches.add(branch)
            # A doctor without a billing row cannot complete or price a procedure (MONEY-RULES 27).
            ensure_billing_row(doctor)
            docs.append((doctor, clinic))
            number = min(11 + clinic, 15)
            for weekday in range(7):
                DoctorHours.objects.get_or_create(
                    doctor=doctor,
                    branch=branch,
                    weekday=weekday,
                    defaults={
                        "start_time": time(9, 0),
                        "end_time": time(17, 0) if clinic == 1 else time(21, 0),
                        "break_start": time(13, 0),
                        "break_end": time(14, 0),
                        "clinic_number": number,
                        "clinic": clinics[("adult", number)],
                    },
                )
        # A dated exception: the second doctor is off a week from the demo day.
        DoctorException.objects.get_or_create(
            doctor=docs[1][0],
            branch=branch,
            date=day + timedelta(days=7),
            defaults={"day_off": True},
        )
        from apps.appointments.services import booking

        patients = list(Patient.objects.filter(branch=branch).order_by("id")[:8])
        reception = User.objects.filter(role__code="reception", branches=branch).first()
        if (
            not patients
            or reception is None
            or Appointment.objects.filter(branch=branch, start__date=day).exists()
        ):
            self.stdout.write("hours seeded; no appointments added")
            return
        for i, (d, hh, mm, minutes, reason, status) in enumerate(DEMO_APPOINTMENTS):
            start = datetime.combine(day, time(hh, mm), tzinfo=CAIRO)
            appt = booking.create_appointment(
                user=reception,
                patient=patients[i % len(patients)],
                doctor_id=docs[d][0].pk,
                start=start,
                end=start + timedelta(minutes=minutes),
                reason=reason,
            )
            if status != "booked":
                # Demo data only: write the status directly so every colour is represented.
                Appointment.objects.filter(pk=appt.pk).update(status=status)
                if status in ("noshow", "postponed"):
                    appt.slots.all().delete()
        self.stdout.write(f"seeded {len(DEMO_APPOINTMENTS)} appointments on {day}")
