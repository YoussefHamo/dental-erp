"""Idempotent synthetic DEMO seed command for Stage 1 (Booking & Appointments)."""

from __future__ import annotations

import os
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.appointments.models import (
    Appointment,
    AppointmentStatus,
    BranchHours,
    Clinic,
    DoctorSchedule,
    WaitlistEntry,
)
from apps.core.models import Branch, RoleCode, User
from apps.core.services.bootstrap import ensure_center_and_branches
from apps.patients.models import Patient
from apps.patients.normalize import normalize_name

CAIRO_TZ = ZoneInfo("Africa/Cairo")


class Command(BaseCommand):
    help = "Seed synthetic DEMO data for Stage 1 Appointments (requires DEMO flags)."

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError("Refusing to seed demo users without DEMO_USERS_ENABLED=1")
        if os.environ.get("DEMO_DATABASE_CONFIRMED") != "1":
            raise CommandError("Refusing to seed demo data without DEMO_DATABASE_CONFIRMED=1")
        password = os.environ.get("DEMO_USER_PASSWORD", "")
        if not password:
            raise CommandError("DEMO_USER_PASSWORD must be set in environment")

        _, branches = ensure_center_and_branches()
        mi = Branch.objects.get(code="MI")
        sm = Branch.objects.get(code="SM")

        demo_users = [
            ("EMP-OWNER", "owner_demo", "مالك المركز (تجريبي)", RoleCode.OWNER, branches),
            ("EMP-2001", "manager_mi", "مدير فرع ميامي (DEMO)", RoleCode.BRANCH_MANAGER, [mi, sm]),
            ("EMP-1042", "reception_mi", "استقبال ميامي (DEMO)", RoleCode.RECEPTION, [mi]),
            ("EMP-4001", "dr_karim", "د. كريم حسن (DEMO)", RoleCode.DOCTOR, [mi]),
            ("EMP-4002", "dr_salma", "د. سلمى عادل (DEMO)", RoleCode.DOCTOR, [mi]),
            ("EMP-4003", "dr_omar", "د. عمر فتحي (DEMO)", RoleCode.DOCTOR, [mi, sm]),
        ]
        user_map: dict[str, User] = {}
        for emp_id, username, full_name, role, user_branches in demo_users:
            user, _ = User.objects.get_or_create(
                employee_id=emp_id,
                defaults={"username": username, "full_name": full_name, "role": role},
            )
            user.username = username
            user.full_name = full_name
            user.role = role
            user.is_active = True
            user.set_password(password)
            user.save()
            user.branches.set(user_branches)
            user_map[emp_id] = user

        # Clinics in MI
        clinics = []
        for idx, name in enumerate(["عيادة 1", "عيادة 2", "عيادة 3", "عيادة 4"], start=1):
            clinic, _ = Clinic.objects.get_or_create(
                branch=mi,
                name=name,
                defaults={
                    "display_order": idx,
                    "is_active": True,
                    "created_by": user_map["EMP-OWNER"],
                },
            )
            clinics.append(clinic)

        # Branch hours: Sat-Thu 09:00-23:00, Fri 14:00-22:00
        for weekday in range(7):
            is_fri = weekday == 4
            BranchHours.objects.update_or_create(
                branch=mi,
                weekday=weekday,
                defaults={
                    "is_closed": False,
                    "open_time": time(14, 0) if is_fri else time(9, 0),
                    "close_time": time(22, 0) if is_fri else time(23, 0),
                    "updated_by": user_map["EMP-OWNER"],
                },
            )

        # Doctor schedules (all 7 weekdays for effortless click-through)
        sched_defs = [
            (user_map["EMP-4001"], clinics[0], time(10, 0), time(20, 0), time(14, 0), time(15, 0)),
            (user_map["EMP-4002"], clinics[1], time(11, 0), time(21, 0), time(15, 0), time(16, 0)),
            (user_map["EMP-4003"], clinics[2], time(12, 0), time(22, 0), time(16, 0), time(17, 0)),
        ]
        for weekday in range(7):
            for doc, clinic, s_t, e_t, bs, be in sched_defs:
                DoctorSchedule.objects.update_or_create(
                    branch=mi,
                    doctor=doc,
                    weekday=weekday,
                    defaults={
                        "clinic": clinic,
                        "start_time": time(14, 0) if weekday == 4 else s_t,
                        "end_time": time(22, 0) if weekday == 4 else e_t,
                        "break_start": None if weekday == 4 else bs,
                        "break_end": None if weekday == 4 else be,
                        "updated_by": user_map["EMP-OWNER"],
                    },
                )

        # Synthetic DEMO patients
        patient_defs = [
            ("MI-00001", "أحمد محمود علي (DEMO)", "+201000000001"),
            ("MI-00002", "فاطمة السيد حسن (DEMO)", "+201000000002"),
            ("MI-00003", "يوسف إبراهيم محمد (DEMO)", "+201000000003"),
            ("MI-00004", "مريم خالد عبد الله (DEMO)", "+201000000004"),
            ("MI-00005", "علي مصطفى سالم (DEMO)", "+201000000005"),
            ("MI-00006", "نورهان طارق فؤاد (DEMO)", "+201000000006"),
            ("MI-00007", "حسن عادل رزق (DEMO)", "+201000000007"),
            ("MI-00008", "سارة مجدي نبيل (DEMO)", "+201000000008"),
        ]
        patients: list[Patient] = []
        for file_num, full_name, phone in patient_defs:
            p, _ = Patient.objects.get_or_create(
                file_number=file_num,
                defaults={
                    "branch": mi,
                    "full_name": full_name,
                    "normalized_name": normalize_name(full_name),
                    "phone": phone,
                    "source": "DEMO",
                    "created_by": user_map["EMP-1042"],
                },
            )
            patients.append(p)

        today = datetime.now(CAIRO_TZ).date()
        is_fri = today.weekday() == 4
        if not Appointment.objects.filter(branch=mi).exists():
            from datetime import timedelta

            def slot(h: int, m: int):
                return datetime.combine(today, time(h, m), tzinfo=CAIRO_TZ)

            appts = [
                (
                    patients[0],
                    user_map["EMP-4001"],
                    clinics[0],
                    slot(14 if is_fri else 10, 0),
                    30,
                    AppointmentStatus.COMPLETED,
                ),
                (
                    patients[1],
                    user_map["EMP-4001"],
                    clinics[0],
                    slot(14 if is_fri else 10, 45),
                    45,
                    AppointmentStatus.ARRIVED,
                ),
                (
                    patients[2],
                    user_map["EMP-4001"],
                    clinics[0],
                    slot(15 if is_fri else 12, 0),
                    30,
                    AppointmentStatus.CONFIRMED,
                ),
                (
                    patients[3],
                    user_map["EMP-4002"],
                    clinics[1],
                    slot(15 if is_fri else 11, 30),
                    60,
                    AppointmentStatus.IN_PROGRESS,
                ),
                (
                    patients[4],
                    user_map["EMP-4002"],
                    clinics[1],
                    slot(16 if is_fri else 13, 0),
                    30,
                    AppointmentStatus.BOOKED,
                ),
                (
                    patients[5],
                    user_map["EMP-4003"],
                    clinics[2],
                    slot(17 if is_fri else 12, 30),
                    45,
                    AppointmentStatus.CANCELLED,
                ),
            ]
            for pat, doc, cl, st, dur, status_val in appts:
                Appointment.objects.create(
                    branch=mi,
                    patient=pat,
                    doctor=doc,
                    clinic=cl,
                    starts_at=st,
                    ends_at=st + timedelta(minutes=dur),
                    duration_minutes=dur,
                    status=status_val,
                    notes="DEMO",
                    created_by=user_map["EMP-1042"],
                )

        if not WaitlistEntry.objects.filter(branch=mi, wait_date=today).exists():
            for pat, doc, dur in [
                (patients[6], user_map["EMP-4001"], 30),
                (patients[7], None, 45),
            ]:
                WaitlistEntry.objects.create(
                    branch=mi,
                    patient=pat,
                    doctor=doc,
                    wait_date=today,
                    duration_minutes=dur,
                    notes="DEMO",
                    created_by=user_map["EMP-1042"],
                )

        self.stdout.write(self.style.SUCCESS("demo seed ok (branch MI)"))
