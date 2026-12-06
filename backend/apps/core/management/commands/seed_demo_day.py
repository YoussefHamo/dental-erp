"""A clean demo day in one branch, built from demo patients only.

The demo database has one real day of history - the day the earlier screenshot runs worked on -
and that day carries the cancelled edge-case bookings those runs left behind. This command builds
the other kind of day: a branch that simply had a day. It creates nothing outside the branch it is
pointed at, and every patient it makes is named as a demo patient, so nothing here can be mistaken
for a real person.

The day's size is a knob: 600 patients is the peak day the demo runs on, 2000 is the stress run
that exists to find the ceiling. The bookings spread over the branch's 17 clinics and the working
day, with the mix a real day has - most bookings never complete, a share arrives and is charted, a
smaller share is charted and invoiced, and a few never come. The named story patients at the end of
the day are the ones the bell and the undo queue carry, so those screens open on something specific.

It is idempotent: run it twice and the day is the same day, and a second date builds a second day.

    DEMO_USERS_ENABLED=1 manage.py seed_demo_day --branch SM --date 2026-12-07 --patients 600

Each day has its own drawer: if the cashier's open shift belongs to another date it is closed at
its expected cash first, and the day opens a fresh one with a counter. So a day's payments, its
drawer and its close all sit on the same date.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.appointments.models import Appointment, AppointmentSlot, DoctorHours, Status
from apps.billing.models import Shift
from apps.billing.services import completed as completed_service
from apps.billing.services import invoices as invoice_service
from apps.billing.services import payments as payment_service
from apps.billing.services import shifts as shift_service
from apps.billing.services.common import CAIRO, paid_toward
from apps.core.errors import DomainError
from apps.core.management.commands._demo_chart_links import ensure_chart_links
from apps.core.management.commands._demo_clinics import (
    ADULT_NUMBERS,
    PEDO_NUMBERS,
    ensure_demo_clinics,
)
from apps.core.management.commands.seed_demo_users import check_demo_allowed
from apps.core.models import Branch, User
from apps.patients.models import Patient

DOCTOR = "EMP-4002"  # د. سلمى حسن, a specialist with a billing row
PATIENTS_PER_DAY = 600  # the peak day; --patients changes it (2000 is the stress run)
RETURNING_SHARE = 0.25  # the rest are faces the branch already knows
RETURNING_POOL = 240  # established patients, split between dates so two days stay distinct
SLOTS_PER_DOCTOR = 48  # 15-minute bookings, 9:00 to 21:00
# How the day divides up. A dental day is mostly bookings; not every patient walks the full path
# from arrival to invoice, and pretending otherwise makes the screens look like a test.
DONE_SHARE = 0.55
ARRIVED_SHARE = 0.08
CONFIRMED_SHARE = 0.15
NOSHOW_SHARE = 0.03
CANCELLED_SHARE = 0.02  # the rest are BOOKED
CHARTED_SHARE = 0.35  # of the finished visits: charted and invoiced
PAID_SHARE = 0.4  # of the invoices: cash at the desk
PART_PAID_PT = 10_000  # one bill is left owing on the day, with this much of it collected
# A stale drawer's bill up to this is collected as the day rolls over; a bigger one closes
# through the branch manager's override, so the demo data carries that path.
SMALL_DEBT_PT = 20_000
INVOICED = [("CONS", 1), ("COMP", 1), ("RCT", 1)]  # the story visits, in order
# The demo clinic doctors are people, not placeholders: a column heading is read all morning, and
# "د. عيادة 4 كبار" reads as an unfinished screen. One name per clinic, so the clinic mapping does
# not change; adult 3 is deliberately long, so the truncation rule is exercised on a real heading.
DEMO_DOCTOR_NAMES = {
    ("pedo", 1): "د. هبة مجدي",
    ("pedo", 2): "د. نهى سمير فؤاد",
    ("adult", 1): "د. محمود عبد الله",
    ("adult", 2): "د. رانيا خالد",
    ("adult", 3): "د. محمد عبد الرحمن الششتاوي",
    ("adult", 4): "د. مصطفى سيد",
    ("adult", 5): "د. دعاء إبراهيم",
    ("adult", 6): "د. عمر فاروق",
    ("adult", 7): "د. إيمان صبري",
    ("adult", 8): "د. طارق منير",
    ("adult", 9): "د. سارة عادل",
    ("adult", 10): "د. ياسر عبد الحميد",
    ("adult", 11): "د. منى شعبان",
    ("adult", 12): "د. حسام الدين فتحي",
    ("adult", 13): "د. آية مصطفى",
    ("adult", 14): "د. كريم رشدي",
    ("adult", 15): "د. نور الهدى سامي",
}
REASONS = ["كشف", "حشو", "تنظيف جير", "متابعة", "علاج عصب", "كشف", "خلع", "تاج"]
FIRST_NAMES = [
    ("نورهان", "female"),
    ("محمود", "male"),
    ("سلمى", "female"),
    ("أحمد", "male"),
    ("مريم", "female"),
    ("كريم", "male"),
    ("هبة", "female"),
    ("يوسف", "male"),
    ("دينا", "female"),
    ("عمر", "male"),
    ("رانيا", "female"),
    ("طارق", "male"),
    ("مي", "female"),
    ("حسام", "male"),
    ("أمنية", "female"),
    ("شريف", "male"),
    ("فاطمة", "female"),
    ("مصطفى", "male"),
    ("ياسمين", "female"),
    ("إبراهيم", "male"),
]
FAMILY_NAMES = [
    "عبد الله",
    "سيد",
    "حسن",
    "فؤاد",
    "محمود",
    "الشريف",
    "عبد الرحمن",
    "صابر",
    "كامل",
    "منصور",
    "النجار",
    "خليل",
    "عبد العزيز",
    "شعبان",
    "الحلواني",
    "رمضان",
]


def _count(value: str) -> int:
    """argparse hook: a patient count, as an int."""
    return int(value)


def _status_for(index: int, live: int) -> str:
    """The day's mix, by position, so the same date always builds the same day.

    `live` is the day's own count: the cancelled ones sit on top of it, at the end, so the day
    holds exactly that many appointments a person can act on (Main, 6 Dec).
    """
    if index >= live:
        return Status.CANCELLED
    share = index / live
    if share < DONE_SHARE:
        return Status.DONE
    if share < DONE_SHARE + ARRIVED_SHARE:
        return Status.ARRIVED
    if share < DONE_SHARE + ARRIVED_SHARE + CONFIRMED_SHARE:
        return Status.CONFIRMED
    if share < DONE_SHARE + ARRIVED_SHARE + CONFIRMED_SHARE + NOSHOW_SHARE:
        return Status.NOSHOW
    return Status.BOOKED


class Command(BaseCommand):
    help = "Seed one clean demo day in one branch, from demo patients only."

    def add_arguments(self, parser):
        parser.add_argument("--branch", default="SM")
        parser.add_argument("--date", required=True, help="YYYY-MM-DD")
        parser.add_argument("--cashier", default="EMP-9001")
        parser.add_argument(
            "--patients",
            type=_count,
            default=PATIENTS_PER_DAY,
            help="how many patients the day holds (600 is the peak day, 2000 the stress run)",
        )

    def handle(self, *args, **options):
        check_demo_allowed()
        day = date.fromisoformat(options["date"])
        try:
            with transaction.atomic():
                self._build(day, options["branch"], options["cashier"], options["patients"])
        except DomainError as exc:
            # A domain refusal is a clean stop, not a traceback: say what it was and what to do.
            raise CommandError(
                f"{day} {options['branch']}: the day could not be built - {exc} "
                f"(code {getattr(exc, 'code', 'unknown')}). Nothing was written: the whole day is "
                f"one transaction. Re-run the same date after fixing that, or use another date."
            ) from exc

    # ------------------------------------------------------------------ the day
    def _build(self, day: date, branch_code: str, cashier_id: str, count: int) -> None:
        if count < 1:
            raise CommandError("--patients must be at least 1.")
        branch = Branch.objects.filter(code=branch_code).first()
        if branch is None:
            raise CommandError(f"No branch {branch_code}.")
        doctor = User.objects.filter(employee_id=DOCTOR).first()
        cashier = User.objects.filter(employee_id=cashier_id).first()
        if doctor is None or cashier is None:
            raise CommandError("The demo doctor or cashier is missing. Run seed_demo_users first.")

        clinics = ensure_demo_clinics(branch)
        self._clinic_doctors(branch, clinics, count)
        doctor.branches.add(branch)

        # A day that already holds bookings is not rebuilt. Without this the run walks straight
        # into uniq_doctor_slot and dies with an IntegrityError halfway through the transaction,
        # which tells the person who ran it neither which day nor what to do about it.
        taken = Appointment.objects.filter(branch=branch, start__date=day).count()
        if taken:
            raise CommandError(
                f"{day} {branch.code}: this day is already seeded - it holds {taken} appointments "
                f"on that date. Nothing was written. Seed a different date, or clear this day "
                f"first."
            )

        # Slots are one row per doctor per fifteen minutes with no branch in the key, and the demo
        # doctor works in every branch - so another branch's day on the same date already holds
        # this date's slots. Say that, instead of dying on uniq_doctor_slot.
        held = AppointmentSlot.objects.filter(slot_start__date=day).count()
        if held:
            raise CommandError(
                f"{day}: this date already holds {held} slots, from another branch's day. "
                f"A slot is one row per doctor per fifteen minutes across the whole database, so "
                f"one date can only hold one branch's day. Clear that day first, or seed a "
                f"different date."
            )

        # A day with a deleted appointment cannot be rebuilt: the row still holds its slot, so a
        # re-run would either collide with it or quietly leave the day short.
        deleted = Appointment.all_objects.filter(
            branch=branch, start__date=day, is_deleted=True
        ).first()
        if deleted is not None:
            raise CommandError(
                f"{day} {branch.code}: appointment {deleted.pk} on this date is deleted, so the "
                f"day cannot be rebuilt around it. Restore it, or seed a different date."
            )

        shift = self._drawer(branch, cashier, day)
        # The cancelled visits are on top of the day's count, not inside it: a 600-patient day
        # holds 600 appointments a person can act on, and the cancellations sit beside that
        # number on the screen instead of reducing it.
        cancelled = round(count * CANCELLED_SHARE)
        patients = self._patients(branch, day, count + cancelled)
        visits = self._visits(branch, day, patients, count)

        ensure_chart_links()
        charted = self._chart(doctor, patients[:2])

        from apps.billing.models import Invoice

        before = Invoice.objects.count()
        finished = [v for v in visits if v.status == Status.DONE]
        invoiced = finished[: int(count * DONE_SHARE * CHARTED_SHARE)]
        invoices = []
        for n, visit in enumerate(invoiced):
            code = INVOICED[n][0] if n < len(INVOICED) else "CONS"
            invoice = self._invoice(cashier, visit.doctor, visit, code, n + 1)
            if invoice is not None:
                invoices.append(invoice)
        made = Invoice.objects.count() - before

        taken = self._payments(cashier, invoices)
        waiting = self._undo(branch, doctor, day, invoiced)
        self._summary(day, branch, shift, patients, charted, made, taken, waiting)

    # ------------------------------------------------------------------ pieces
    def _clinic_doctors(self, branch: Branch, clinics, count: int) -> list[User]:
        """Enough demo doctors for the day, one per clinic in turn.

        A booking carries a doctor and a doctor's week carries one clinic per weekday, so the
        clinics a day can hold is the number of doctors in session. One doctor takes 48
        fifteen-minute bookings between nine and nine, so 2000 patients needs 42 of them.
        """
        from apps.billing.services.pricing import ensure_billing_row

        keys = [("pedo", n) for n in PEDO_NUMBERS] + [("adult", n) for n in ADULT_NUMBERS]
        wanted = max(len(keys), -(-count // SLOTS_PER_DOCTOR))
        role_id = User.objects.get(employee_id=DOCTOR).role_id
        made: list[User] = []
        for index in range(wanted):
            key = keys[index % len(keys)]
            employee_id = f"EMP-41{index + 1:02d}"
            user = User.objects.filter(employee_id=employee_id).first()
            if user is None:
                # These doctors are demo accounts like the rest, so they take the demo password.
                user = User.objects.create_user(
                    employee_id=employee_id,
                    password=os.environ["DEMO_USER_PASSWORD"],
                    full_name=DEMO_DOCTOR_NAMES[key],
                    role_id=role_id,
                )
            # A doctor made before the names were real keeps the placeholder; rename in place, so a
            # rebuild of an existing demo database shows the same names as a fresh one.
            name = DEMO_DOCTOR_NAMES[key]
            if user.full_name != name:
                user.full_name = name
                user.save(update_fields=["full_name"])
            user.branches.add(branch)
            ensure_billing_row(user)
            for weekday in range(7):
                DoctorHours.objects.get_or_create(
                    doctor=user,
                    branch=branch,
                    weekday=weekday,
                    defaults={
                        "start_time": time(9, 0),
                        "end_time": time(21, 0),
                        "clinic_number": key[1],
                        "clinic": clinics[key],
                    },
                )
            made.append(user)
        return made

    def _roll_the_debt_forward(self, shift, cashier: User) -> bool:
        """Collect the small bills a stale drawer still carries; report whether a big one is left.

        A demo day must not be blocked by a rule the clinic needs, and it must not dodge it either:
        the small ones are collected as the cashier would, and whatever is genuinely large closes
        through the branch manager's override, so the demo data carries that path (Youssef, 6 Dec).
        """
        from django.db.models import F

        from apps.billing import selectors
        from apps.billing.models import Invoice, InvoiceStatus

        owing = (
            Invoice.objects.filter(shift=shift, status=InvoiceStatus.ISSUED)
            .annotate(received_pt=selectors._received_pt())
            .filter(total_pt__gt=F("received_pt"))
            .order_by("pk")
        )
        left = False
        for inv in owing:
            remaining = inv.total_pt - inv.received_pt
            if remaining > SMALL_DEBT_PT:
                left = True
                continue
            payment_service.take_payment(
                user=cashier, invoice_id=inv.pk, method="cash", amount_pt=remaining
            )
        return left

    def _drawer(self, branch: Branch, cashier: User, day: date) -> Shift:
        """The day's own drawer.

        The old code reused any open shift, so every later date dropped its cash into the drawer
        the first date opened (reviewer, 6 Dec). Now a drawer from another date is closed at its
        expected cash and the day opens its own, with a counter, so the day's payments, its drawer
        and its close all belong to the same date.
        """
        from apps.appointments.models import Counter

        current = (
            Shift.objects.filter(user=cashier, branch=branch, closed_at__isnull=True)
            .order_by("-opened_at")
            .first()
        )
        if current is not None and current.opened_at.date() != day:
            closer, override = cashier, ""
            if self._roll_the_debt_forward(current, cashier):
                manager = (
                    User.objects.filter(role__code="branch_manager", branches=branch)
                    .order_by("pk")
                    .first()
                )
                if manager is not None:
                    closer = manager
                    override = "قفل بيانات العرض: فواتير كبيرة لسه مفتوحة على الدرج"
            shift_service.close_shift(
                user=closer,
                shift_id=current.pk,
                counted_cash_pt=shift_service.shift_totals(current)["expected_cash_pt"],
                note="أُقفل لما بدأ يوم تالٍ في بيانات العرض",
                override_reason=override,
            )
            # The service stamps "now", and in a seed "now" is the day the command ran - which can
            # be before the drawer opened, so the shift screen showed a drawer closed before it
            # opened. Close it at the end of its own day instead (reviewer, 6 Dec).
            # The business date is the Cairo one: opened_at is stored UTC-aware, so a drawer
            # opened at 01:00 Cairo carries the previous UTC date and would close on the wrong day.
            business_day = timezone.localtime(current.opened_at, CAIRO).date()
            Shift.objects.filter(pk=current.pk).update(closed_at=self._at(business_day, 21, 0))
            current = None
        if current is not None:
            return current
        counter = Counter.objects.filter(branch=branch).order_by("sort_order", "pk").first()
        shift = shift_service.open_shift(
            user=cashier,
            branch_id=branch.pk,
            opening_float_pt=0,
            counter_id=counter.pk if counter else None,
        )
        Shift.objects.filter(pk=shift.pk).update(opened_at=self._at(day, 9, 0))
        shift.refresh_from_db()
        return shift

    def _patients(self, branch: Branch, day: date, count: int) -> list[Patient]:
        """The day's faces: a quarter the branch already knows, the rest new file numbers.

        File numbers come from the date, so the same date always names the same people and a second
        date builds a second set. The established pool is split between dates, so two days still add
        up to more distinct people than either day holds.
        """
        day_index = (day - date(2026, 1, 1)).days
        returning = int(count * RETURNING_SHARE)
        people: list[Patient] = []
        for n in range(count - returning):
            first, gender = FIRST_NAMES[(day_index + n) % len(FIRST_NAMES)]
            family = FAMILY_NAMES[(day_index * 3 + n) % len(FAMILY_NAMES)]
            people.append(
                self._patient(
                    branch, f"{branch.code}-{day:%m%d}{n + 1:04d}", f"{first} {family}", gender
                )
            )
        start = (day_index % 2) * (RETURNING_POOL // 2)
        for n in range(returning):
            pool = (start + n) % RETURNING_POOL
            first, gender = FIRST_NAMES[pool % len(FIRST_NAMES)]
            family = FAMILY_NAMES[pool % len(FAMILY_NAMES)]
            people.append(
                self._patient(branch, f"{branch.code}-R{pool + 1:03d}", f"{first} {family}", gender)
            )
        return people

    def _visits(
        self, branch: Branch, day: date, patients: list[Patient], live: int | None = None
    ) -> list[Appointment]:
        """The day's bookings, spread over the doctors and the whole working day."""
        doctors = list(
            User.objects.filter(employee_id__startswith="EMP-41", is_active=True).order_by(
                "employee_id"
            )
        )
        if not doctors:
            doctors = [User.objects.get(employee_id=DOCTOR)]
        open_hour, close_hour = 9, 21
        per_doctor = (close_hour - open_hour) * 4  # 15-minute bookings
        made: list[Appointment] = []
        live = len(patients) if live is None else live
        for index, patient in enumerate(patients):
            status = _status_for(index, live)
            doctor = doctors[index % len(doctors)]
            slot = index // len(doctors)
            start = self._at(day, open_hour + (slot % per_doctor) // 4, 15 * (slot % 4))
            appointment = Appointment.all_objects.filter(
                branch=branch, doctor=doctor, start=start
            ).first()
            if appointment is not None:
                made.append(appointment)
                continue
            appointment = Appointment.objects.create(
                branch=branch,
                patient=patient,
                doctor=doctor,
                start=start,
                end=start + timedelta(minutes=15),
                status=status,
                reason=REASONS[index % len(REASONS)],
            )
            AppointmentSlot.objects.create(appointment=appointment, doctor=doctor, slot_start=start)
            made.append(appointment)
        return made

    def _chart(self, doctor: User, patients: list[Patient]) -> int:
        """Two demo patients start the day with something planned on their chart.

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

    def _at(self, day: date, hour: int, minute: int) -> datetime:
        return datetime.combine(day, time(hour, minute), tzinfo=CAIRO)

    def _patient(self, branch: Branch, file_number: str, name: str, gender: str) -> Patient:
        digits = "".join(ch for ch in file_number if ch.isdigit())[-6:]
        patient, _ = Patient.all_objects.get_or_create(
            branch=branch,
            file_number=file_number,
            defaults={
                "full_name": name,
                "name_search": name,
                "phone_raw": f"0100 {digits[:3]} {digits[3:]}",
                "phone": f"+2010{digits}",
                "gender": gender,
            },
        )
        return patient

    def _invoice(self, cashier: User, doctor: User, visit: Appointment, code: str, n: int):
        """Complete the procedure in the chart, then issue the charge the completion created.

        Since 5 Dec a completion puts its own charge on the patient's open draft (MONEY-RULES 21
        and 32), so there is no draft to build here: the cashier issues the one the completion
        made. Building one with create_draft_from_entries refused the entry the completion had
        already billed - "That procedure is already on an invoice".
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
            raise CommandError(f"No procedure {code}. Run seed_demo first.")
        entry = ToothEntry.objects.filter(
            patient=visit.patient, appointment=visit, status="completed"
        ).first()
        if entry is None:
            procedure_type = ProcedureType.objects.filter(billing_procedure=procedure).first()
            if procedure_type is None:
                raise CommandError(f"No chart procedure type for {code}. Run seed_demo first.")
            entry = record_entry(
                user=doctor,
                patient=visit.patient,
                dentition="permanent",
                tooth=f"{11 + (n % 8):02d}",
                procedure_type_id=procedure_type.pk,
                status="completed",
                appointment_id=visit.pk,
            )
            completed_at = self._at(visit.start.date(), visit.start.hour, visit.start.minute)
            ToothEntry.objects.filter(pk=entry.pk).update(
                priced_at=completed_at, completed_at=completed_at
            )
            entry.refresh_from_db()
        from apps.billing.models import InvoiceStatus

        if entry.invoice_line_id is not None:
            invoice = entry.invoice_line.invoice
        else:
            draft = completed_service.create_draft_from_entries(
                user=cashier, patient=visit.patient, entry_ids=[entry.pk]
            )
            invoice = draft
        if invoice.status != InvoiceStatus.ISSUED:
            invoice = invoice_service.issue(user=cashier, invoice_id=invoice.pk)
        Invoice.objects.filter(pk=invoice.pk).update(
            invoice_date=visit.start.date(),
            appointment=visit,
            issued_at=self._at(visit.start.date(), visit.start.hour, visit.start.minute),
        )
        invoice.refresh_from_db()
        return invoice

    def _payments(self, cashier: User, invoices: list) -> int:
        """Cash at the desk on a share of the day's invoices, stamped on the day."""
        from apps.billing.models import Payment

        if not invoices:
            return 0
        take = max(1, int(len(invoices) * PAID_SHARE))
        # One bill is left owing on purpose: the desk should meet the close refusal and the reason
        # box in the data it clicks through, and the next day's rollover then carries the manager's
        # override (Main, 6 Dec). The biggest bill takes a part payment, which stamps the drawer it
        # was collected at, and the rest stays owed - above the small-debt line, so the override is
        # the only way that drawer closes.
        owing_one = max(invoices, key=lambda inv: inv.total_pt) if len(invoices) > 1 else None
        total = 0
        for invoice in invoices[:take]:
            if paid_toward(invoice.pk) > 0:
                continue
            amount = invoice.total_pt
            if amount <= 0:
                continue
            if owing_one is not None and invoice.pk == owing_one.pk:
                part = min(PART_PAID_PT, amount // 2)
                if part > 0:
                    payment = payment_service.take_payment(
                        user=cashier, invoice_id=invoice.pk, method="cash", amount_pt=part
                    )
                    Payment.objects.filter(pk=payment.pk).update(
                        received_at=self._at(invoice.invoice_date, 13, 0)
                    )
                    total += part
                continue
            payment = payment_service.take_payment(
                user=cashier, invoice_id=invoice.pk, method="cash", amount_pt=amount
            )
            Payment.objects.filter(pk=payment.pk).update(
                received_at=self._at(invoice.invoice_date, 13, 0)
            )
            total += amount
        return total

    def _undo(self, branch: Branch, doctor: User, day: date, visits: list[Appointment]) -> int:
        """Two of the day's billed procedures wait for an undo decision, so the bell has real rows.

        Main, 6 Dec: every database the reviewer built had zero notification rows, so the bell and
        its unread badge were the one part of the day nothing could show. These go through the
        chart's own request path, which is what fills the bell. The request row and its notices are
        both stamped on the demo day: the bell reads right either way, but the undo queue screen is
        in the demo run and would otherwise show the day the command ran.
        """
        from apps.chart.models import ToothEntry, UndoRequest
        from apps.chart.services import request_undo
        from apps.core.models import Notification

        manager = (
            User.objects.filter(role__code="branch_manager", branches=branch).order_by("pk").first()
        )
        asks = [
            (
                doctor,
                visits[0] if visits else None,
                "المريض رجع بيشتكي من الكشف، محتاج نراجع الإجراء.",
            ),
            (
                manager,
                visits[1] if len(visits) > 1 else None,
                "المريض اعترض على الفاتورة، عايزين نراجع الإجراء.",
            ),
        ]
        waiting = 0
        stamp = self._at(day, 14, 20)
        for asker, visit, reason in asks:
            if asker is None or visit is None:
                continue
            entry = ToothEntry.objects.filter(
                patient=visit.patient, appointment=visit, status="completed"
            ).first()
            if entry is None or UndoRequest.objects.filter(entry=entry).exists():
                continue
            row = request_undo(user=asker, entry=entry, reason=reason)
            waiting += 1
            UndoRequest.objects.filter(pk=row.pk).update(created_at=stamp, updated_at=stamp)
            Notification.objects.filter(
                object_type="chart.UndoRequest", object_id=str(row.pk)
            ).update(created_at=stamp, updated_at=stamp)
        return waiting

    def _summary(self, day, branch, shift, patients, charted, made, taken, waiting) -> None:
        """One line, and every number on it true of the thing it names.

        The date's totals and this run's additions are different things: a second run of the same
        date adds nothing while the day still holds its work, so they are labelled separately.
        """
        from apps.billing.models import Invoice
        from apps.chart.models import ToothEntry, UndoRequest
        from apps.core.models import Notification

        day_visits = Appointment.objects.filter(branch=branch, start__date=day).count()
        day_invoices = Invoice.objects.filter(
            branch=branch, invoice_date=day, status="issued"
        ).count()
        day_paid = sum(
            paid_toward(i.pk)
            for i in Invoice.objects.filter(branch=branch, invoice_date=day, status="issued")
        )
        day_entries = ToothEntry.objects.filter(
            appointment__branch=branch, appointment__start__date=day, is_deleted=False
        ).count()
        day_undone = UndoRequest.objects.filter(
            branch=branch, created_at__date=day, status="requested"
        ).count()
        day_unread = Notification.objects.filter(
            branch=branch, kind="undo_requested", read_at__isnull=True, created_at__date=day
        ).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"{day} {branch.code}: the day holds {len(patients)} patients, {day_visits} "
                f"appointments, {day_entries} chart entries, {day_invoices} issued invoices, "
                f"{day_paid // 100}.{day_paid % 100:02d} collected, {day_undone} undo requests "
                f"waiting ({day_unread} unread bell rows), drawer {shift.pk} opened "
                f"{shift.opened_at:%Y-%m-%d}. This run added {charted} chart entries, {made} "
                f"invoices, {waiting} undo requests and {taken // 100}.{taken % 100:02d} collected."
            )
        )
