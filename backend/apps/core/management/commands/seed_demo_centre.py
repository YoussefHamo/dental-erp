"""A whole working centre, not an empty shell (Youssef, 7 Dec).

He signs in as any role and finds a centre that is running: every role has a holder in every
branch, the branches have patients, a day with the shapes a real day has, charts at every stage,
invoices and payments, the reviewer's queue in every state it can be in, refunds in every state,
and a drawer that was opened and one that was closed.

It is a command, not a script, and it sits in the family the seeds already form (seed_core,
seed_demo_users, seed_demo_billing, seed_demo_day): the same guard (DEMO_USERS_ENABLED=1 and
DEMO_USER_PASSWORD, refused on a production-like setup), the same services the application uses,
and the same behaviour on a second run - a second run finds what the first one made and writes
nothing new, so a fresh database comes up the same way as an existing one.

What it made is marked, so it can be taken away again: every account is EMP-<branch>-<slot>, every
patient carries source="DEMO-CENTRE", and the clinics and counters it adds are named ... ديمو.
Nothing else is touched - the two companies, the patients already in the database, the owner's
account and the price lists stay exactly as they are, and a price he already has for a company,
branch, grade and procedure is never written over.

--purge takes the demo away again, in one transaction. It removes the demo patients, their
appointments, the approval queue, the doctors' week and the demo clinics and counters, and it
deactivates the accounts. It does not remove money: every invoice, its lines, every payment, the
drawers those payments were taken in, the refund queue that names them and the chart entries
behind them stay, because a payment is append-only in this system. It prints what it removed and
what it kept, row type by row type.

    DEMO_USERS_ENABLED=1 DEMO_USER_PASSWORD=... manage.py seed_demo_centre
    DEMO_USERS_ENABLED=1 DEMO_USER_PASSWORD=... manage.py seed_demo_centre --purge

The 11pm week (Youssef, 7 Dec: "Appointment slots run 9am to 8pm. He wants them to 11pm"): the code
never capped the day, so the 8pm was the saved week itself. This command writes 09:00-23:00 for
every branch and every doctor it makes, and migration appointments/0011 raises a live week that
closed earlier to 23:00, so a fresh centre and the running one agree.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.appointments.models import (
    Appointment,
    BranchHours,
    Clinic,
    Counter,
    CounterClinic,
    DoctorHours,
    Status,
)
from apps.appointments.services import booking
from apps.appointments.services.schedule import CAIRO
from apps.billing.management.commands.seed_demo import COMPANIES
from apps.billing.management.commands.seed_demo_billing import CATALOGUE
from apps.billing.models import (
    DoctorGrade,
    Invoice,
    InvoiceLine,
    Payment,
    Procedure,
    ProcedurePrice,
    RefundRequest,
    Shift,
)
from apps.billing.services import payments as payment_service
from apps.billing.services import refunds as refund_service
from apps.billing.services import shifts as shift_service
from apps.billing.services.pricing import ensure_billing_row, grade_of, price_for
from apps.chart.models import ProcedureType, Surface, ToothEntry
from apps.chart.services import record_entry, set_entry_status
from apps.core.errors import DomainError
from apps.core.management.commands._demo_centre_data import (
    APPROVAL_PERCENT_BP,
    APPROVAL_REASONS,
    APPROVALS,
    AREAS,
    BILL_STATES,
    BIRTH_YEARS,
    BRANCHES,
    CANCELLED_VISITS,
    CHART,
    DOCTOR_SLOTS,
    FAMILY_NAMES,
    FIRST_NAMES,
    GENDERS,
    HISTORY_DAYS,
    HISTORY_VISITS,
    NAMES,
    REFUND_REASONS,
    ROLES,
    VISITS,
)
from apps.core.management.commands._demo_chart_links import LINKS
from apps.core.management.commands.seed_demo_users import check_demo_allowed
from apps.core.models import Branch, Role, User
from apps.insurance.models import ApprovalRequest, Company, CompanyKind
from apps.insurance.services import approvals as approval_service
from apps.insurance.services import companies as company_service
from apps.patients.models import Patient
from apps.patients.services import patients as patient_service

# The mark on every patient this command makes. seed_demo uses "DEMO"; a distinct value is what
# makes --purge exact, because it never touches a patient the earlier seeds made.
DEMO_SOURCE = "DEMO-CENTRE"
# The branch furniture this command adds, named so it can be found and removed. The seventeen real
# clinics a demo branch may already have are not touched.
DEMO_CLINIC = "عيادة ديمو"
DEMO_COUNTER = "كونتر ديمو"
PREFIXES = ("010", "011", "012", "015")
PATIENTS_PER_BRANCH = 40
# Of the forty: six on each of the two companies. Every state the reviewer's queue can be in needs
# a corporate patient behind it, and a corporate patient needs a card number and a price list.
CORPORATE_PER_BRANCH = 12
OPEN_TIME = time(9, 0)
CLOSE_TIME = time(23, 0)
OPENING_FLOAT_PT = 50_000
PAY_METHODS = ("cash", "card", "vodafone_cash", "instapay", "orange_cash")
# The refund queue in every state it can be in, in the order the payments are handed out.
REFUND_STATES = ("requested", "approved", "rejected", "paid", "cancelled")


def live_password() -> str:
    """The password for the accounts this command creates on the live host.

    `check_demo_allowed` refuses a TLS production-like setup, and that refusal is right for the
    seeds that reset named demo passwords. This command never resets an account it did not create,
    so on live the only thing it needs is the intent in the environment: the demo flag and a
    password for the accounts it is about to make (Youssef, 7 Dec).
    """
    if os.environ.get("DEMO_USERS_ENABLED") != "1":
        raise CommandError("Set DEMO_USERS_ENABLED=1 to create demo accounts (never automatic).")
    password = os.environ.get("DEMO_USER_PASSWORD", "")
    if not password:
        raise CommandError("Set DEMO_USER_PASSWORD for the accounts this command creates.")
    try:
        validate_password(password)
    except ValidationError as exc:
        raise CommandError(f"DEMO_USER_PASSWORD is not usable: {' '.join(exc.messages)}") from exc
    return password


class Command(BaseCommand):
    help = (
        "Seed a whole demo centre: every role in every branch, patients, a working day, approvals "
        "and refunds in every state. Needs DEMO_USERS_ENABLED=1 and DEMO_USER_PASSWORD."
    )

    def add_arguments(self, parser):
        parser.add_argument("--date", help="YYYY-MM-DD for the working day, default today")
        parser.add_argument(
            "--patients-per-branch",
            type=int,
            default=PATIENTS_PER_BRANCH,
            help=f"how many demo patients each branch holds (default {PATIENTS_PER_BRANCH})",
        )
        parser.add_argument(
            "--live",
            action="store_true",
            help="run on the live host: creates what is missing and never resets an existing "
            "account's password",
        )
        parser.add_argument(
            "--purge",
            action="store_true",
            help=(
                "take the demo away: its patients, appointments, approval queue, doctor week "
                "and demo clinics, and deactivate its accounts. Money is never removed - "
                "invoices, their lines, payments, the shifts they were taken in, the refund "
                "queue and the chart entries behind them stay, and are counted out"
            ),
        )

    def handle(self, *args, **options):
        live = bool(options.get("live"))
        # On live the TLS refusal is lifted, because nothing here rewrites an existing password.
        password = live_password() if live else check_demo_allowed()
        if options["purge"]:
            self._purge()
            return
        per_branch = options["patients_per_branch"]
        if per_branch < CORPORATE_PER_BRANCH:
            raise CommandError(
                f"--patients-per-branch must be at least {CORPORATE_PER_BRANCH}: every approval "
                f"state needs a corporate patient behind it."
            )
        day = date.fromisoformat(options["date"]) if options.get("date") else timezone.localdate()
        try:
            with transaction.atomic():
                self._restore(per_branch)
                self._build(day, per_branch, password, live=live)
        except DomainError as exc:
            # A domain refusal is a clean stop, not a traceback: the whole centre is one
            # transaction, so a refused run leaves the database exactly as it found it.
            detail = getattr(exc, "field_errors", None) or getattr(exc, "details", None) or ""
            raise CommandError(
                f"the demo centre could not be built - {exc} "
                f"(code {getattr(exc, 'code', 'unknown')}). {detail} Nothing was written."
            ) from exc

    @staticmethod
    def _restore(per_branch: int) -> None:
        """Bring the demo's own rows back instead of colliding with them after a --purge.

        Hard delete is disabled, so a purge leaves every row in the table with is_deleted set. Two
        of them block a rebuild: a patient's phone number is how a re-run recognises its own
        people, and a booking's slot row stays behind, so a fresh booking at the same time is
        refused as taken. The rest of the purged rows are simply made again.
        """
        # The newest set only: a database purged and rebuilt twice holds more than one generation
        # of the same people, and their card numbers repeat by design, so bringing both back would
        # collide with itself.
        ids: list[int] = []
        for code in BRANCHES:
            branch = Branch.objects.filter(code=code).first()
            if branch is None:
                continue
            ids += list(
                Patient.all_objects.filter(branch=branch, source=DEMO_SOURCE, is_deleted=True)
                .order_by("-id")
                .values_list("pk", flat=True)[:per_branch]
            )
        if not ids:
            return
        Patient.all_objects.filter(pk__in=ids).update(is_deleted=False, deleted_at=None)
        Appointment.all_objects.filter(patient_id__in=ids, is_deleted=True).update(
            is_deleted=False, deleted_at=None
        )

    # ------------------------------------------------------------------ the centre
    def _build(self, day: date, per_branch: int, password: str, *, live: bool = False) -> None:
        # The same three seeds a demo starts with, so this command works on a fresh database on
        # its own: the centre and its six branches, the named demo accounts and the owner, and the
        # price catalogue with the chart types linked to it.
        call_command("seed_core")
        if not live:
            # The named demo accounts are the ones that reset their password on every run, which is
            # right on a demo database and never on live (Youssef, 7 Dec). The centre's own staff
            # below hold every role in every branch either way, and on live nothing here rewrites
            # a password that already exists.
            call_command("seed_demo_users")
        call_command("seed_demo_billing")
        companies, owner = self._companies(password)
        self._week_to_eleven()
        self._price_lists(companies)
        for code in BRANCHES:
            branch = Branch.objects.get(code=code)
            staff = self._staff(branch, password, reset_password=not live)
            patients = self._patients(branch, staff["REC"], per_branch, companies)
            self._drawers(branch, staff["REC"], day)
            self._day(branch, staff, patients, day)
            self._approvals(branch, staff, patients, owner)
            self._refunds(branch, staff, patients)
        self._summary(day, per_branch)

    def _companies(self, password: str) -> tuple[dict[str, tuple[Company, int | None]], User]:
        """The two contracted companies, and the percent of the cash price each one pays.

        They are the ones seed_demo makes; a database that has never run it gets them here. This
        never renames or reprices a company that already exists - the live centre's two companies
        are the owner's, not the demo's.
        """
        # The live centre already has its owner; a demo database has the named one. Either way the
        # demo companies are attributed to an owner that exists rather than to a made-up account.
        owner = (
            User.objects.filter(role__code="owner").order_by("pk").first()
            or User.objects.filter(employee_id="EMP-9001").first()
        )
        if owner is None:
            # A fresh database that never ran the named demo accounts: the centre brings its own
            # owner, so the command still works on its own (a demo database only - on live the
            # owner is already there).
            owner = User.objects.create_user(
                employee_id="EMP-CENTRE-OWNER",
                password=password,
                full_name="مالك المركز التجريبي",
                role=Role.objects.get(code="owner"),
            )
        made: dict[str, tuple[Company, int | None]] = {}
        for name, percent in COMPANIES:
            company = Company.objects.filter(name=name, is_deleted=False).first()
            if company is None:
                # A percent company, which is what the demo's two are: the centre price is the
                # gross and the company carries its share of it. A price-list company leaves the
                # coverage to the patient's card instead, and a card that covers everything bills
                # nobody - the completion would land on an invoice of zero.
                company = company_service.create_company(
                    user=owner,
                    values={
                        "name": name,
                        "contact": "حسابات الشركة: 0100 000 000 0 (تجريبي)",
                        "kind": "percent",
                        "share_percent_bp": percent * 100,
                    },
                )
            # The percentage is the company's own, never the demo's idea of it: on live the two
            # companies are the owner's and their share is what he contracted. A price-list
            # company has none, and the demo has no basis to invent one.
            made[name] = (company, company.share_percent_bp)
        return made, owner

    def _week_to_eleven(self) -> None:
        """Every branch trades 09:00 to 23:00, all seven days.

        A branch with no rows is open around the clock, which reads as a 24-hour grid; a branch
        that closed at 20:00 is what put the 8pm on his screen. Seven open days is what a demo
        needs: a closed weekday would greet him with an empty calendar.
        """
        for code in BRANCHES:
            branch = Branch.objects.get(code=code)
            for weekday in range(7):
                BranchHours.all_objects.update_or_create(
                    branch=branch,
                    weekday=weekday,
                    defaults={
                        "open_time": OPEN_TIME,
                        "close_time": CLOSE_TIME,
                        "is_deleted": False,
                    },
                )

    def _price_lists(self, companies: dict[str, tuple[Company, int | None]]) -> None:
        """Each company's list in every branch, at its own share of the centre's price.

        Without a company price for its own branch a corporate patient has nothing to be priced
        at, and the reviewer's request would come out at zero - which is the gap this closes.

        One key at a time: a price that already exists for that company, branch, grade and
        procedure is his, whatever its date, and is never written over. A key with no price at all
        is written, because a missing price is the zero the demo is here to avoid. A price-list
        company is skipped: its list is his own data, and its patients are priced from it.
        """
        cash = {code: (spec, cons) for code, _n, _c, spec, cons in CATALOGUE}
        grades = list(DoctorGrade.objects.all())
        procedures = {p.code: p for p in Procedure.objects.all()}
        for code in BRANCHES:
            branch = Branch.objects.get(code=code)
            for company, percent_bp in companies.values():
                if not percent_bp:
                    continue
                for grade in grades:
                    for proc_code, procedure in procedures.items():
                        amounts = cash.get(proc_code)
                        if amounts is None:
                            continue
                        if ProcedurePrice.objects.filter(
                            procedure=procedure,
                            branch=branch,
                            grade=grade,
                            company=company,
                        ).exists():
                            continue
                        # The catalogue's numbers are pounds; money is piasters, and the
                        # company's share is basis points (8000 = 80%).
                        pounds = amounts[0] if grade.code == "specialist" else amounts[1]
                        ProcedurePrice.objects.create(
                            procedure=procedure,
                            branch=branch,
                            grade=grade,
                            company=company,
                            effective_from=date(2026, 1, 1),
                            amount_pt=pounds * 100 * percent_bp // 10_000,
                        )

    # ------------------------------------------------------------------ people
    def _staff(
        self, branch: Branch, password: str, *, reset_password: bool = True
    ) -> dict[str, User]:
        """One holder of every role in this branch, and three doctors sitting in three clinics.

        The id carries the mark: EMP-<branch>-<slot>. A re-run resets the password and the name of
        an account it made before, exactly as seed_demo_users does for the named accounts, so a
        rebuilt database never leaves an account nobody knows the password to.
        """
        roles = {role.code: role for role in Role.objects.all()}
        clinics = self._demo_clinics(branch)
        staff: dict[str, User] = {}
        for slot, role_code in ROLES.items():
            employee_id = f"EMP-{branch.code}-{slot}"
            name = NAMES[branch.code][slot]
            user = User.objects.filter(employee_id=employee_id).first()
            made = user is None
            if user is None:
                user = User.objects.create_user(
                    employee_id=employee_id,
                    password=password,
                    full_name=name,
                    role=roles[role_code],
                )
            # A --purge leaves the account in place, deactivated, because the audit log names it
            # and that log is append-only. A later run brings it back rather than colliding with
            # the employee id it still holds.
            user.is_active = True
            user.username = employee_id
            user.full_name = name
            user.role = roles[role_code]
            if made or reset_password:
                # On live only the account this run created gets a password: an account that was
                # already there keeps the one its holder knows (Youssef, 7 Dec).
                user.set_password(password)
            user.save()
            user.branches.add(branch)
            if role_code == "doctor":
                ensure_billing_row(user)
                clinic, number = clinics[slot]
                for weekday in range(7):
                    # Live rows: a purged week is soft-deleted, and a doctor with no live hours
                    # cannot be booked at any time at all.
                    DoctorHours.objects.get_or_create(
                        doctor=user,
                        branch=branch,
                        weekday=weekday,
                        defaults={
                            "start_time": OPEN_TIME,
                            "end_time": CLOSE_TIME,
                            "break_start": time(14, 0),
                            "break_end": time(15, 0),
                            "clinic_number": number,
                            "clinic": clinic,
                        },
                    )
            staff[slot] = user
        return staff

    @staticmethod
    def _live_or_revived(model, defaults: dict | None = None, **lookup):
        """The row if it is live, the same row brought back if it was purged, else a new one.

        A purge soft-deletes. A rebuild must neither keep pointing at a row no screen shows nor
        make a second copy of the same furniture, so a row that exists only deleted is revived in
        place - the same move _restore makes for a patient.
        """
        row = model.objects.filter(**lookup).first()
        if row is not None:
            return row
        row = model.all_objects.filter(**lookup).first()
        if row is not None:
            model.all_objects.filter(pk=row.pk).update(is_deleted=False, deleted_at=None)
            row.is_deleted = False
            return row
        return model.objects.create(**lookup, **(defaults or {}))

    def _demo_clinics(self, branch: Branch) -> dict[str, tuple[Clinic, int]]:
        """Three clinics in one counter, one per doctor, named as demo furniture."""
        counter = self._live_or_revived(
            Counter, {"sort_order": 90}, branch=branch, name_ar=DEMO_COUNTER
        )
        made: dict[str, tuple[Clinic, int]] = {}
        for number, slot in enumerate(DOCTOR_SLOTS, start=1):
            name = f"{DEMO_CLINIC} {number}"
            clinic = self._live_or_revived(
                Clinic, {"sort_order": 90 + number}, branch=branch, name_ar=name
            )
            CounterClinic.objects.get_or_create(
                counter=counter, clinic=clinic, defaults={"position": number}
            )
            made[slot] = (clinic, number)
        return made

    # ------------------------------------------------------------------ patients
    def _patients(
        self,
        branch: Branch,
        reception: User,
        per_branch: int,
        companies: dict[str, tuple[Company, int | None]],
    ) -> list[Patient]:
        """This branch's demo patients, made once and found again on a second run.

        The first twelve are corporate - six on each company - because every approval and refund
        state needs a company behind it; the rest are cash. Names, phones and districts are
        Alexandria's, and the phone numbers are deterministic so a re-run recognises its own.
        """
        existing = list(Patient.objects.filter(branch=branch, source=DEMO_SOURCE).order_by("id"))
        if len(existing) >= per_branch:
            return existing
        partners = list(companies.values())
        offset = BRANCHES.index(branch.code) * per_branch
        for index in range(len(existing), per_branch):
            n = offset + index
            first = FIRST_NAMES[n % len(FIRST_NAMES)]
            family = FAMILY_NAMES[(n // len(FIRST_NAMES) + n) % len(FAMILY_NAMES)]
            gender = GENDERS[n % len(FIRST_NAMES)]
            digits = f"{n:08d}"
            data = {
                "full_name": f"{first} {family}",
                # The four prefixes the validator takes (010, 011, 012, 015): 013 and 014 are not
                # real mobile lines and the patient service refuses them.
                "phone_raw": f"{PREFIXES[n % len(PREFIXES)]} {digits[:4]} {digits[4:]}",
                "gender": gender,
                "birth_date": date(BIRTH_YEARS[n % len(BIRTH_YEARS)], n % 12 + 1, n % 27 + 1),
                "address": f"{AREAS[n % len(AREAS)]}، الإسكندرية",
                "source": DEMO_SOURCE,
            }
            if index < CORPORATE_PER_BRANCH:
                company, percent_bp = partners[index % len(partners)]
                data["payer_type"] = "corporate"
                data["company_id"] = company.pk
                if company.kind == "price_list" and percent_bp:
                    # Only a price-list company reads the coverage off the card. On live the two
                    # companies are the owner's own, and a card that covers everything would leave
                    # every completion with nothing for the patient to pay, so the card carries the
                    # company's own percent instead. A percent company keeps the card at 100%: its
                    # share is its own, and the patient service refuses a percent on the card.
                    data["coverage_percent_bp"] = percent_bp
                data["medical_card_number"] = f"{branch.code}-{n:04d}"
                data["card_expiry"] = date(2027, 12, 31)
            existing.append(patient_service.create_patient(user=reception, data=data))
        return existing

    # ------------------------------------------------------------------ the drawer
    def _drawers(self, branch: Branch, reception: User, day: date) -> None:
        """Yesterday's drawer opened and closed at its own expected cash, and today's left open.

        Both belong to the branch's reception, because a cashier's money lists answer for the
        drawer they stood behind (MONEY-RULES 38) and the refund queue needs an open one.
        """
        counter = Counter.objects.filter(branch=branch, name_ar=DEMO_COUNTER).first()
        closed_before = Shift.objects.filter(
            user=reception, branch=branch, closed_at__isnull=False
        ).exists()
        if not closed_before:
            shift = shift_service.open_shift(
                user=reception,
                branch_id=branch.pk,
                opening_float_pt=OPENING_FLOAT_PT,
                counter_id=counter.pk if counter else None,
            )
            opened = datetime.combine(day - timedelta(days=1), time(9, 0), tzinfo=CAIRO)
            Shift.objects.filter(pk=shift.pk).update(opened_at=opened)
            shift.refresh_from_db()
            # Closed at exactly what it should hold: a drawer that balances is the ordinary case,
            # and the seed_demo_day path already carries the one that does not.
            expected = shift_service.shift_totals(shift)["expected_cash_pt"]
            shift_service.close_shift(user=reception, shift_id=shift.pk, counted_cash_pt=expected)
            Shift.objects.filter(pk=shift.pk).update(
                closed_at=datetime.combine(day - timedelta(days=1), time(21, 0), tzinfo=CAIRO)
            )
        if not Shift.objects.filter(user=reception, branch=branch, closed_at__isnull=True).exists():
            shift_service.open_shift(
                user=reception,
                branch_id=branch.pk,
                opening_float_pt=OPENING_FLOAT_PT,
                counter_id=counter.pk if counter else None,
            )

    # ------------------------------------------------------------------ the day
    def _day(
        self, branch: Branch, staff: dict[str, User], patients: list[Patient], day: date
    ) -> None:
        """The day itself, plus five days behind it so the reports and the drawer have history."""
        visits = self._visits(branch, staff, patients, day, VISITS)
        visits += self._visits(branch, staff, patients, day, CANCELLED_VISITS)
        for back in HISTORY_DAYS:
            self._visits(branch, staff, patients, day - timedelta(days=back), HISTORY_VISITS)
        self._charts(branch, staff, visits, patients)

    def _visits(
        self,
        branch: Branch,
        staff: dict[str, User],
        patients: list[Patient],
        day: date,
        plan: tuple[tuple[int, int, int, int, str, str], ...],
    ) -> list[Appointment]:
        """Book the plan through the booking service, then write the status the day shows.

        The status is written directly, as seed_demo_day does for its demo day: a visit that
        arrived or was charted is history, and no service moves an appointment to done on its own.
        """
        doctors = [staff[slot] for slot in DOCTOR_SLOTS]
        reception = staff["REC"]
        # The day belongs to the whole list, a company patient and a cash one in turn: a branch's
        # morning is not twelve company patients and then a crowd of cash ones, and a company
        # whose card covers the whole price bills nothing, so the money rows need both.
        corporate = [p for p in patients if p.payer_type == "corporate"]
        cash = [p for p in patients if p.payer_type != "corporate"]
        order: list[Patient] = []
        for position in range(max(len(corporate), len(cash))):
            if position < len(cash):
                order.append(cash[position])
            if position < len(corporate):
                order.append(corporate[position])
        made: list[Appointment] = []
        for index, (which, hour, minute, minutes, status, reason) in enumerate(plan):
            doctor = doctors[which % len(doctors)]
            start = datetime.combine(day, time(hour, minute), tzinfo=CAIRO)
            # Live rows only: a purged run's appointments are soft-deleted, and reusing one would
            # put today's statuses on a row no screen can see.
            appointment = Appointment.objects.filter(
                branch=branch, doctor=doctor, start=start
            ).first()
            if appointment is None:
                appointment = booking.create_appointment(
                    user=reception,
                    patient=order[index % len(order)],
                    doctor_id=doctor.pk,
                    start=start,
                    end=start + timedelta(minutes=minutes),
                    reason=reason,
                )
                if status != Status.BOOKED:
                    Appointment.objects.filter(pk=appointment.pk).update(status=status)
                    appointment.status = status
                    if status in (Status.NOSHOW, Status.POSTPONED, Status.CANCELLED):
                        # A visit that gave its slot back holds none.
                        appointment.slots.all().delete()
            made.append(appointment)
        return made

    def _charts(
        self, branch: Branch, staff: dict[str, User], visits: list[Appointment], patients
    ) -> None:
        """A chart at every stage, and the money that follows a completion.

        The five finished visits carry one procedure each: four completed and one still in
        progress. A completion issues its own bill the moment its price is frozen, so the bills
        start issued: the first is paid in full at the desk, the second is paid across two methods,
        and the rest are still owed. The planned procedures come with the approvals below, so the
        tooth view keeps every colour it has.
        """
        done = [visit for visit in visits if visit.status == Status.DONE]
        reception = staff["REC"]
        rows = [row for row in CHART if row[4] in ("completed", "in_progress")]
        bills = 0
        for index, visit in enumerate(done):
            row = rows[index % len(rows)]
            # A completed procedure has to be priceable by the patient's payer. When it is not -
            # a price-list company with no price for it - the visit keeps its patient and its
            # appointment, the procedure stays planned on it, and the completion and its money go
            # to a patient in the branch whose payer can price it. The demo is never blocked by a
            # price list that is his, and never adds a price to it.
            target, with_appointment = visit.patient, True
            if row[4] == "completed":
                procedure = self._procedure_for(row[0])
                today = timezone.localdate()
                if procedure is not None and not self._completion_bills(
                    target, visit.doctor, procedure, today
                ):
                    target = next(
                        (
                            other
                            for other in patients
                            if self._completion_bills(other, visit.doctor, procedure, today)
                        ),
                        None,
                    )
                    if target is None:
                        continue
                    with_appointment = False
            entry = self._record(visit, row, patient=target, with_appointment=with_appointment)
            if entry is None:
                continue
            if row[4] != "completed" or entry.invoice_line_id is None:
                continue
            invoice = self._invoice_of(entry)
            if invoice is None:
                continue
            state = BILL_STATES[bills % len(BILL_STATES)]
            bills += 1
            if state == "unpaid":
                # Issued and still owed: the desk has not taken the money yet.
                continue
            # Every method but cash carries a reference, so the demo's card and wallet payments
            # are numbered the way a real transfer is.
            method = PAY_METHODS[index % len(PAY_METHODS)]
            reference = "" if method == "cash" else f"DEMO-{branch.code}-{bills:02d}"
            if state == "split":
                # Two methods on one bill: half on a card, half in cash.
                payment_service.take_payment(
                    user=reception,
                    invoice_id=invoice.pk,
                    method=method,
                    reference=reference,
                    amount_pt=invoice.total_pt // 2,
                    payer_name=invoice.patient.full_name,
                )
                payment_service.take_payment(
                    user=reception,
                    invoice_id=invoice.pk,
                    method="cash",
                    amount_pt=invoice.total_pt - invoice.total_pt // 2,
                    payer_name=invoice.patient.full_name,
                )
                continue
            payment_service.take_payment(
                user=reception,
                invoice_id=invoice.pk,
                method=method,
                reference=reference,
                amount_pt=invoice.total_pt,
                payer_name=invoice.patient.full_name,
            )

    @staticmethod
    def _can_price(patient, doctor, procedure, day) -> bool:
        """Whether this patient's payer has a price for this procedure on this day.

        A price-list company is the owner's own data. The demo never adds to it and is never
        blocked by it: a procedure it has no price for is simply not completed on its patient.
        """
        company = patient.company if patient.payer_type == "corporate" else None
        try:
            price_for(procedure, patient.branch_id, grade_of(doctor.pk), day, company=company)
        except DomainError:
            return False
        return True

    def _completion_bills(self, patient, doctor, procedure, day) -> bool:
        """Whether completing this procedure on this patient issues a bill it can pay.

        Two things have to hold, and the live centre is why. The payer must have a price for the
        procedure, because freezing the price raises without one and the demo must never refuse on
        a price list that is his. And the patient's share of that price must be more than nothing,
        because a card that covers the whole price bills nobody: the branch would keep the
        completion and lose the bill.
        """
        if not self._can_price(patient, doctor, procedure, day):
            return False
        company = patient.company if patient.payer_type == "corporate" else None
        if company is None:
            return True
        coverage = (
            patient.coverage_percent_bp
            if company.kind == CompanyKind.PRICE_LIST
            else (company.share_percent_bp or 0)
        )
        return coverage < 10_000

    def _procedure_for(self, billing_code: str) -> Procedure | None:
        """The billing procedure a catalogue code prices as."""
        type_id = self._type_for(billing_code)
        if type_id is None:
            return None
        found = ProcedureType.objects.filter(pk=type_id).first()
        return found.billing_procedure if found is not None else None

    def _record(
        self, visit: Appointment, row, *, patient=None, with_appointment: bool = True
    ) -> ToothEntry | None:
        code, tooth, dentition, surface, status = row
        type_id = self._type_for(code)
        if type_id is None:
            return None
        patient = patient or visit.patient
        if ToothEntry.objects.filter(
            patient=patient, tooth=tooth, procedure_type_id=type_id
        ).exists():
            return None
        entry = record_entry(
            user=visit.doctor,
            patient=patient,
            dentition=dentition,
            tooth=tooth,
            procedure_type_id=type_id,
            surface=surface if surface in Surface.values else Surface.WHOLE,
            appointment_id=visit.pk if with_appointment else None,
        )
        if status in ("completed", "in_progress"):
            entry = set_entry_status(user=visit.doctor, entry=entry, status=status)
        return entry

    def _type_for(self, billing_code: str) -> int | None:
        """The chart type that bills as this catalogue code (the link _demo_chart_links makes)."""
        for chart_code, code in LINKS.items():
            if code == billing_code:
                found = ProcedureType.objects.filter(code=chart_code).first()
                if found is not None:
                    return found.pk
        return None

    def _invoice_of(self, entry: ToothEntry) -> Invoice | None:
        line = InvoiceLine.objects.filter(pk=entry.invoice_line_id).first()
        return line.invoice if line is not None else None

    # ------------------------------------------------------------------ the reviewer's desk
    def _approvals(
        self, branch: Branch, staff: dict[str, User], patients: list[Patient], owner: User
    ) -> None:
        """One request per state the queue can hold: waiting, approved, partial, rejected,
        cancelled, and one reversed after it had gone to the company."""
        reception, reviewer = staff["REC"], staff["REV"]
        corporate = [p for p in patients if p.payer_type == "corporate"] or patients
        day = timezone.localdate()
        for index, (state, code, tooth) in enumerate(APPROVALS):
            procedure = self._procedure_for(code)
            if procedure is None:
                continue
            # The same rule as a completion: a patient whose payer cannot price this procedure is
            # not asked about it, because the request would be a zero the owner never set.
            able = [p for p in corporate if self._can_price(p, staff["DOC1"], procedure, day)]
            if not able:
                continue
            patient = able[index % len(able)]
            if ApprovalRequest.objects.filter(patient=patient, entry__tooth=tooth).exists():
                continue
            type_id = self._type_for(code)
            if type_id is None:
                continue
            # The row it made before is found again: the chart is not part of what a purge takes,
            # so a rebuild must not stack a second procedure on the same tooth.
            entry = ToothEntry.objects.filter(patient=patient, tooth=tooth).order_by("id").first()
            if entry is None:
                entry = record_entry(
                    user=staff["DOC1"],
                    patient=patient,
                    dentition="permanent",
                    tooth=tooth,
                    procedure_type_id=type_id,
                )
            request = approval_service.request_approval(
                user=reception, entry=entry, reason="موافقة شركة على الإجراء"
            )
            if state == "waiting":
                continue
            if state == "cancelled":
                approval_service.cancel_request(user=reception, request_id=request.pk)
                continue
            if state == "reversed_after_sent":
                approval_service.decide_approval(
                    user=reviewer, request=request, company_percent_bp=10_000
                )
                # The real path is the owner un-completing a line that had already gone to the
                # company, which needs a month's claim to have been sent first. Demo data writes
                # the two columns instead, and says so here rather than pretending otherwise.
                ApprovalRequest.objects.filter(pk=request.pk).update(
                    reversed_at=timezone.now(), reversed_by=owner, reversed_after_sent=True
                )
                continue
            approval_service.decide_approval(
                user=reviewer,
                request=request,
                company_percent_bp=APPROVAL_PERCENT_BP[state],
                reason=APPROVAL_REASONS.get(state, ""),
            )

    def _refunds(self, branch: Branch, staff: dict[str, User], patients: list[Patient]) -> None:
        """The refund queue in every state: waiting, approved, rejected, paid out, cancelled.

        The desk asks, the reviewer answers, the desk pays - the four eyes rule 14 asks for, with
        three different people doing the three steps.
        """
        reception, reviewer = staff["REC"], staff["REV"]
        # The payments with no live refund request on them. Joining through `refund_requests`
        # would count a purged one (that join reads every row, deleted or not), and a purge leaves
        # nothing behind but the money - so the queue would never refill after one.
        claimed = RefundRequest.objects.values("payment_id")
        payments = list(
            Payment.objects.filter(
                invoice__patient__branch=branch,
                invoice__patient__source=DEMO_SOURCE,
                kind="payment",
            )
            .exclude(pk__in=claimed)
            .select_related("invoice")
            .order_by("id")[: len(REFUND_STATES)]
        )
        # The states rotate with the branch as well, so all five exist across the centre even
        # though one branch's day only pays out enough times for four of them.
        start = BRANCHES.index(branch.code)
        for index, (payment, state) in enumerate(zip(payments, REFUND_STATES, strict=False)):
            state = REFUND_STATES[(start + index) % len(REFUND_STATES)]
            # The same view the purge leaves behind: a purged queue is gone, so a rebuild fills
            # it again instead of finding rows no screen can see and skipping every payment.
            if RefundRequest.objects.filter(payment=payment).exists():
                continue
            amount = min(int(payment.amount_pt), 5_000)
            row = refund_service.request_refund(
                user=reception,
                payment_id=payment.pk,
                amount_pt=amount,
                reason=REFUND_REASONS[index % len(REFUND_REASONS)],
            )
            if state == "requested":
                continue
            if state == "cancelled":
                # The manager's valve, not the desk's: a promise nobody collected is taken back
                # with a reason, and the reviewer still sees it on his list.
                refund_service.cancel_refund(
                    user=staff["MGR"],
                    request_id=row.pk,
                    note="المريض صرف المبلغ نقدًا من الفرع، فالطلب اتلغى بالاتفاق",
                )
                continue
            if state == "rejected":
                refund_service.reject_refund(
                    user=reviewer, request_id=row.pk, note="مش مستحق - الإجراء اتعمل"
                )
                continue
            refund_service.approve_refund(user=reviewer, request_id=row.pk)
            if state == "paid":
                refund_service.execute_refund(user=reception, request_id=row.pk)

    # ------------------------------------------------------------------ purge
    @staticmethod
    def _remove(rows) -> None:
        """Take the rows away one at a time.

        Hard delete is disabled on every business model (BACKEND_STANDARDS s2), so a queryset's
        delete refuses outright; a row's own delete is the soft one those standards allow.
        """
        for row in rows:
            row.delete()

    def _purge(self) -> None:
        """Take the demo's people, their day and the queues away, and leave the money where it is.

        The marks are the account ids (EMP-<branch>-<slot>), the patient source (DEMO-CENTRE) and
        the demo clinics' names. One transaction: a purge either happens or it does not.

        What it takes: the patients, their appointments, the approval queue, the doctors' week,
        the demo clinics and their counters. The accounts stay, deactivated, because the audit log
        names them and that log is append-only.

        What it leaves: every invoice, its lines, every payment, the drawers those payments were
        taken in, the refund queue that names them, and the chart entries the lines came from.
        Money is append-only in this system, so a purge that cleared the ledger would contradict
        the rule it is meant to respect. Every kept row is counted out below, so what a purge
        leaves behind is read, not guessed.
        """
        with transaction.atomic():
            marked = list(
                User.objects.filter(
                    employee_id__in=[f"EMP-{code}-{slot}" for code in BRANCHES for slot in ROLES]
                )
            )
            patients = Patient.objects.filter(source=DEMO_SOURCE)
            invoices = Invoice.objects.filter(patient__in=patients)
            payments = Payment.objects.filter(invoice__in=invoices)
            kept = {
                "invoices": invoices.count(),
                "invoice lines": InvoiceLine.objects.filter(invoice__in=invoices).count(),
                "payments": payments.count(),
                "refund requests": RefundRequest.objects.filter(payment__in=payments).count(),
                "shifts": Shift.objects.filter(user__in=marked).count(),
                "chart entries": ToothEntry.objects.filter(patient__in=patients).count(),
            }
            removed = {
                "approval requests": ApprovalRequest.objects.filter(patient__in=patients).count(),
                "appointments": Appointment.objects.filter(patient__in=patients).count(),
                "patients": patients.count(),
            }
            # The refund queue stays with the money it names; the approval queue is not money and
            # goes, so a rebuild fills it again.
            self._remove(ApprovalRequest.objects.filter(patient__in=patients))
            self._remove(Appointment.objects.filter(patient__in=patients))
            # The drawers stay with the payments: a payment names the shift it was taken in, and
            # a refund paid out later reads that shift. Removing it under a kept payment is the
            # same contradiction as removing the payment itself.
            self._remove(DoctorHours.objects.filter(doctor__in=marked))
            # The doctor's billing row stays: it carries the grade the owner set, which is the
            # person's, not the demo day's - and its one-to-one would collide with a fresh row.
            self._remove(patients)
            for code in BRANCHES:
                branch = Branch.objects.get(code=code)
                # The counter first: its join rows cascade, and a clinic a counter still holds is
                # protected from deletion. The join rows are not money and are removed outright.
                CounterClinic.objects.filter(counter__branch=branch).delete()
                self._remove(Counter.objects.filter(branch=branch, name_ar=DEMO_COUNTER))
                self._remove(Clinic.objects.filter(branch=branch, name_ar__startswith=DEMO_CLINIC))
            # The accounts stay, deactivated and unassigned, because the audit log names them and
            # that log is append-only (SECURITY.md s8). Every screen lists live users only, and a
            # later run brings them back instead of colliding with the ids they still hold.
            for user in marked:
                user.branches.clear()
            User.objects.filter(pk__in=[user.pk for user in marked]).update(is_active=False)
        for label, count in removed.items():
            self.stdout.write(f"removed {count} {label}")
        self.stdout.write(
            f"deactivated {len(marked)} demo accounts (kept for the audit log, signed out of every "
            f"branch)"
        )
        # Named one by one: a purge that says only "the ledger stayed" leaves the reader to guess
        # what that covers.
        for label, count in kept.items():
            self.stdout.write(f"kept {count} {label} (money is never removed)")

    # ------------------------------------------------------------------ summary
    def _summary(self, day: date, per_branch: int) -> None:
        staff = User.objects.filter(employee_id__startswith="EMP-").count()
        demo_patients = Patient.objects.filter(source=DEMO_SOURCE).count()
        approvals = ApprovalRequest.objects.filter(patient__source=DEMO_SOURCE).count()
        refunds = RefundRequest.objects.filter(invoice__patient__source=DEMO_SOURCE).count()
        invoices = Invoice.objects.filter(patient__source=DEMO_SOURCE).count()
        self.stdout.write(
            f"demo centre ready for {day}: {len(BRANCHES)} branches, {staff} demo accounts, "
            f"{demo_patients} demo patients ({per_branch} a branch), {invoices} invoices, "
            f"{approvals} approval requests, {refunds} refund requests. "
            f"Sign in as EMP-MI-REC, EMP-MI-MGR, EMP-MI-DOC1, EMP-MI-REV ... (DEMO_USER_PASSWORD)."
        )
