"""A clean demo day in one branch, built from demo patients only.

The demo database has one real day of history - the day the earlier screenshot runs worked on -
and that day carries the cancelled edge-case bookings those runs left behind. This command builds
the other kind of day: a branch that simply had a day. It creates nothing outside the branch it is
pointed at, and every patient it makes is named as a demo patient, so nothing here can be mistaken
for a real person.

It is idempotent: run it twice and the day is the same day.

    DEMO_USERS_ENABLED=1 manage.py seed_demo_day --branch SM --date 2026-12-06 --cashier EMP-9001

The doctor it uses (EMP-4002) is given the branch and a week of hours; the cashier opens a drawer.
Three of the finished visits are charted by the doctor and then billed from those completed
procedures - the way the clinic actually works - and one payment is taken. So the revenue block and
the invoice block on the reports screen describe the same work instead of two different things.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.appointments.models import Appointment, AppointmentSlot, DoctorHours, Status
from apps.billing.models import Shift
from apps.billing.services import completed as completed_service
from apps.billing.services import invoices as invoice_service
from apps.billing.services import payments as payment_service
from apps.billing.services.common import CAIRO, paid_toward
from apps.core.management.commands._demo_clinics import ensure_demo_clinics
from apps.core.management.commands.seed_demo_users import check_demo_allowed
from apps.core.models import Branch, User
from apps.patients.models import Patient

DOCTOR = "EMP-4002"  # د. سلمى حسن, a specialist with a billing row
# The day: hour, minute, status. Three finished visits, one that never came, one in the chair,
# two more booked, and one more at the end of the evening.
VISITS = [
    (9, 0, Status.DONE),
    (10, 0, Status.DONE),
    (11, 30, Status.DONE),
    (12, 30, Status.NOSHOW),
    (13, 30, Status.ARRIVED),
    (15, 0, Status.CONFIRMED),
    (16, 30, Status.BOOKED),
    (18, 0, Status.BOOKED),
]
REASONS = ["كشف", "حشو", "تنظيف جير", "متابعة", "كشف", "علاج عصب", "كشف", "خلع"]
DEMO_PATIENTS = [
    ("مريض تجريبي 1", "female"),
    ("مريض تجريبي 2", "male"),
    ("مريض تجريبي 3", "female"),
    ("مريض تجريبي 4", "male"),
    ("مريض تجريبي 5", "female"),
    ("مريض تجريبي 6", "male"),
    ("مريض تجريبي 7", "female"),
    ("مريض تجريبي 8", "male"),
]
# The first three visits are invoiced: (procedure code, quantity).
INVOICED = [("CONS", 1), ("COMP", 1), ("RCT", 1)]
PAYMENT_PT = 50_000  # 500.00 EGP, cash, on the first of those invoices


class Command(BaseCommand):
    help = "Seed one clean demo day in one branch, from demo patients only."

    def add_arguments(self, parser):
        parser.add_argument("--branch", default="SM")
        parser.add_argument("--date", required=True, help="YYYY-MM-DD")
        parser.add_argument("--cashier", default="EMP-9001")

    @transaction.atomic
    def handle(self, *args, **options):
        check_demo_allowed()
        day = date.fromisoformat(options["date"])
        branch = Branch.objects.filter(code=options["branch"]).first()
        if branch is None:
            raise CommandError(f"No branch {options['branch']}.")
        doctor = User.objects.filter(employee_id=DOCTOR).first()
        cashier = User.objects.filter(employee_id=options["cashier"]).first()
        if doctor is None or cashier is None:
            raise CommandError("The demo doctor or cashier is missing. Run seed_demo_users first.")

        # The branch's clinics and counters, and this doctor in the first adult clinic, so a fresh
        # demo day opens on a doctor inside a counter rather than on an empty day view.
        clinics = ensure_demo_clinics(branch)
        doctor.branches.add(branch)
        for weekday in range(7):
            DoctorHours.objects.get_or_create(
                doctor=doctor,
                branch=branch,
                weekday=weekday,
                defaults={
                    "start_time": time(9, 0),
                    "end_time": time(21, 0),
                    "clinic_number": 1,
                    "clinic": clinics[("adult", 1)],
                },
            )

        patients = [
            self._patient(branch, i, name, gender)
            for i, (name, gender) in enumerate(DEMO_PATIENTS, 1)
        ]
        visits = [self._visit(branch, doctor, day, i, patients[i]) for i in range(len(VISITS))]

        shift = Shift.objects.filter(user=cashier, branch=branch, closed_at__isnull=True).first()
        if shift is None:
            shift = Shift.objects.create(
                branch=branch, user=cashier, opened_at=self._at(day, 9, 0), opening_float_pt=0
            )

        charted = self._chart(doctor, patients)

        invoices = []
        for n, (visit, (code, _quantity)) in enumerate(
            zip(visits[: len(INVOICED)], INVOICED, strict=True), start=1
        ):
            invoice = self._invoice(cashier, doctor, visit, code, n)
            if invoice is not None:
                invoices.append(invoice)

        taken = self._payment(cashier, invoices)

        self.stdout.write(
            self.style.SUCCESS(
                f"{day} {branch.code}: {len(patients)} demo patients, {len(visits)} visits, "
                f"{charted} chart entries, "
                f"{len(invoices)} issued invoices, {taken // 100}.{taken % 100:02d} collected "
                f"in one cash payment."
            )
        )

    def _chart(self, doctor: User, patients: list[Patient]) -> int:
        """Two demo patients start the day with something on their chart.

        Main, 6 Dec: the live signal's chart stamp had no rows behind it in a review database, so
        the claim that it moves was untested there. These are planned entries, which need no price
        and no plan, so a database without the price list still gets them.
        """
        from apps.chart.models import ProcedureType, ToothEntry
        from apps.chart.services import record_entry

        kind = ProcedureType.objects.first()
        if kind is None:
            return 0
        made = 0
        for n, patient in enumerate(patients[:2], start=1):
            tooth = f"{21 + n:02d}"
            if ToothEntry.all_objects.filter(patient=patient, tooth=tooth).exists():
                continue
            record_entry(
                user=doctor,
                patient=patient,
                dentition="permanent",
                tooth=tooth,
                procedure_type_id=kind.pk,
                status="planned",
            )
            made += 1
        return made

    # ------------------------------------------------------------------ pieces
    def _at(self, day: date, hour: int, minute: int) -> datetime:
        return datetime.combine(day, time(hour, minute), tzinfo=CAIRO)

    def _patient(self, branch: Branch, n: int, name: str, gender: str) -> Patient:
        patient, _ = Patient.all_objects.get_or_create(
            branch=branch,
            file_number=f"{branch.code}-D{n:03d}",
            defaults={
                "full_name": name,
                "name_search": name,
                "phone_raw": f"0100 000 00{n:02d}",
                "phone": f"+2010000000{n:02d}",
                "gender": gender,
            },
        )
        return patient

    def _visit(
        self, branch: Branch, doctor: User, day: date, i: int, patient: Patient
    ) -> Appointment:
        hour, minute, status = VISITS[i]
        start = self._at(day, hour, minute)
        appointment = Appointment.objects.filter(branch=branch, doctor=doctor, start=start).first()
        if appointment is None:
            appointment = Appointment.objects.create(
                branch=branch,
                patient=patient,
                doctor=doctor,
                start=start,
                end=start + timedelta(minutes=30),
                status=status,
                reason=REASONS[i],
            )
            # The slot rows are what stops a second booking landing on this one.
            for step in range(0, 30, 15):
                AppointmentSlot.objects.get_or_create(
                    doctor=doctor,
                    slot_start=start + timedelta(minutes=step),
                    defaults={"appointment": appointment},
                )
        return appointment

    def _invoice(self, cashier: User, doctor: User, visit: Appointment, code: str, n: int):
        """Complete the procedure in the chart, then bill the completed entry.

        This is the real order (spec 04: a completed procedure is the only source of the numbers),
        and it is what makes the reports screen's revenue and invoice blocks describe one day's
        work. The earlier version wrote invoice lines directly, which left the two blocks
        describing different things.
        """
        from apps.billing.models import Invoice, Procedure
        from apps.chart.models import ProcedureType, ToothEntry
        from apps.chart.services import record_entry

        existing = Invoice.objects.filter(
            patient=visit.patient, appointment=visit, status="issued"
        ).first()
        if existing is not None:
            return existing
        procedure = Procedure.objects.filter(code=code).first()
        if procedure is None:
            raise CommandError(f"No procedure {code}.")
        entry = ToothEntry.objects.filter(
            patient=visit.patient, status="completed", invoice_line__isnull=False
        ).first()
        if entry is None:
            procedure_type = ProcedureType.objects.filter(billing_procedure=procedure).first()
            if procedure_type is None:
                raise CommandError(f"No chart procedure type for {code}.")
            entry = record_entry(
                user=doctor,
                patient=visit.patient,
                dentition="permanent",
                tooth=f"{11 + n:02d}",
                procedure_type_id=procedure_type.pk,
                status="completed",
            )
            # The service stamps completion with "now"; a seeded day has to sit on its own date.
            completed_at = self._at(visit.start.date(), visit.start.hour, visit.start.minute)
            ToothEntry.objects.filter(pk=entry.pk).update(priced_at=completed_at)
            entry.refresh_from_db()
        draft = completed_service.create_draft_from_entries(
            user=cashier, patient=visit.patient, entry_ids=[entry.pk]
        )
        invoice = invoice_service.issue(user=cashier, invoice_id=draft.pk)
        # The services stamp "now"; a seeded day has to sit on its own date or the money would land
        # on the day the command ran instead of the day it is demonstrating.
        Invoice.objects.filter(pk=invoice.pk).update(
            invoice_date=visit.start.date(),
            issued_at=self._at(visit.start.date(), visit.start.hour, visit.start.minute),
        )
        invoice.refresh_from_db()
        return invoice

    def _payment(self, cashier: User, invoices: list) -> int:
        if not invoices:
            return 0
        invoice = invoices[0]
        if paid_toward(invoice.pk) > 0:
            return 0
        amount = min(PAYMENT_PT, invoice.total_pt)
        if amount <= 0:
            return 0
        payment = payment_service.take_payment(
            user=cashier, invoice_id=invoice.pk, method="cash", amount_pt=amount
        )
        from apps.billing.models import Payment

        Payment.objects.filter(pk=payment.pk).update(
            received_at=self._at(invoice.invoice_date, 13, 0)
        )
        return amount
