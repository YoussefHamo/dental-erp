"""One command that makes a click-through demo: users, patients, schedule, prices, a shift and one
invoice. Synthetic data only. Refuses to run unless DEMO_USERS_ENABLED=1 and
DEMO_DATABASE_CONFIRMED=1, the guard seed_demo_users owns: the first says "seed demo accounts", the
second says "this database is a demo one". Safe to run twice."""

from __future__ import annotations

from datetime import date, datetime, time

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.billing.management.commands.seed_demo_billing import CATALOGUE
from apps.billing.models import DoctorGrade, Invoice, Payment, Procedure, ProcedurePrice
from apps.billing.services import invoices, payments, shifts
from apps.billing.services.common import CAIRO, first_counter_id, open_shift_of
from apps.core.management.commands.seed_demo_users import check_demo_allowed
from apps.core.models import AuditAction, Branch, Role, User
from apps.core.services.audit import record_audit
from apps.insurance.models import Company
from apps.insurance.services import companies as company_service
from apps.patients.models import Patient
from apps.patients.services import patients as patient_service

# Invented names and phone numbers. Not real people.
PATIENTS = [
    ("نورهان سيد عبد الحميد", "0100 274 8815", "female", date(1992, 11, 2)),
    ("أحمد علي محمود", "0111 530 4412", "male", date(1985, 3, 14)),
    ("مريم حسن إبراهيم", "0122 876 3320", "female", date(1998, 7, 21)),
    ("محمود عبد الرحمن سالم", "0155 410 9087", "male", date(1979, 1, 30)),
    ("سارة خالد فتحي", "0100 663 7741", "female", date(2004, 9, 9)),
    ("عمر يوسف حمدي", "0128 305 1196", "male", date(2012, 5, 17)),
]


# Company name, and the company price as a percent of the cash price (EGP x percent = piasters).
COMPANIES = [("شركة النيل للتأمين الطبي", 80), ("مجموعة الدلتا الصحية", 65)]
DEMO_CARD = "NC-2026-0042"
# The demo's own day, in the past so today is free for a seeded peak day. Its invoices are dated
# with it: the services stamp today, which is right in the clinic and wrong here, because an
# invoice dated today would land in the peak day's money beside a day built by seed_demo_day and
# show a different total for the same inputs.
BASE_DAY = date(2026, 12, 5)


def _owner(password: str) -> User:
    """The owner the demo money is attributed to, found by role rather than by a seeded id.

    seed_demo_users no longer creates an owner: that account belongs to the deployment (seed_owner),
    its password is its holder's, and a seed must not be able to overwrite it (Youssef, 8 Dec). A
    demo database that has no owner at all gets the demo's own placeholder - the same one
    seed_demo_centre makes - so the one-command demo still works on a fresh database. It is only
    ever created when there is no owner to touch, and the demo guard has already passed.
    """
    owner = User.objects.filter(role__code="owner").order_by("pk").first()
    if owner is not None:
        return owner
    owner = User.objects.create_user(
        employee_id="EMP-CENTRE-OWNER",
        password=password,
        full_name="مالك المركز التجريبي",
        role=Role.objects.get(code="owner"),
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=owner,
        object_type="core.User",
        object_id=owner.pk,
        after={"password_changed": True, "source": "seed_demo"},
    )
    return owner


class Command(BaseCommand):
    help = "Seed a complete local demo (synthetic data). Needs DEMO_USERS_ENABLED=1."

    def handle(self, *args, **options):
        password = check_demo_allowed()  # first: a refused run must not write anything
        call_command("seed_core")
        call_command("seed_demo_users")  # refuses unless enabled, validates the password
        branch = Branch.objects.get(code="MI")
        reception = User.objects.get(employee_id="EMP-1042")
        if not Patient.objects.filter(branch=branch).exists():
            for name, phone, gender, born in PATIENTS:
                patient_service.create_patient(
                    user=reception,
                    data={
                        "full_name": name,
                        "phone_raw": phone,
                        "gender": gender,
                        "birth_date": born,
                        "source": "DEMO",
                    },
                )
        # The base demo day sits in the past, so today is free for a seeded peak day. Without this
        # a fresh database cannot hold a 600-patient day on today's date at all.
        call_command("seed_demo_schedule", date=BASE_DAY.isoformat())
        call_command("seed_demo_billing")
        if open_shift_of(reception, branch.pk) is None:
            # A branch that runs counters needs one to open a shift (MONEY-RULES 38): without it
            # the cashier's money list would answer for no drawer at all.
            shifts.open_shift(
                user=reception,
                branch_id=branch.pk,
                opening_float_pt=50_000,
                counter_id=first_counter_id(branch),
            )
        if not Invoice.objects.exists():
            patient = Patient.objects.filter(branch=branch).order_by("id").first()
            doctor = User.objects.get(employee_id="EMP-4001")
            procs = {p.code: p.pk for p in Procedure.objects.all()}
            draft = invoices.create_draft(
                user=reception,
                patient=patient,
                doctor_id=doctor.pk,
                lines=[
                    invoices.LineIn(procedure_id=procs["CONS"]),
                    invoices.LineIn(procedure_id=procs["COMP"], tooth="26"),
                ],
            )
            inv = invoices.issue(user=reception, invoice_id=draft.pk)
            payments.take_payment(
                user=reception,
                invoice_id=inv.pk,
                method="cash",
                amount_pt=50_000,
                payer_name=patient.full_name,
            )
            # After the payment, not before: _stamp_day dates the payment too, and a payment that
            # does not exist yet cannot be dated (the reviewer read a cash payment stamped with the
            # moment the command ran, against an invoice dated 2026-12-05).
            self._stamp_day(inv)
        self._corporate(reception, branch, password)
        # The owner works in every branch: their screens and the switcher cover the whole center.
        # Set here rather than by hand, or a rebuild is not reproducible.
        _owner(password).branches.set(Branch.objects.filter(is_deleted=False))
        self.stdout.write(
            "demo ready: EMP-1042 reception, EMP-2001 manager, EMP-3001 accountant, "
            "EMP-4001 doctor (password: DEMO_USER_PASSWORD); the owner is this deployment's own, "
            "or EMP-CENTRE-OWNER on a database that had none"
        )

    def _stamp_day(self, invoice: Invoice) -> None:
        """Put the invoice, and any payment against it, on the demo's own day.

        Written the same way seed_demo_day dates its invoices: the services stamp the moment they
        run, and the day this data belongs to is BASE_DAY.
        """
        stamp = datetime.combine(BASE_DAY, time(13, 0), tzinfo=CAIRO)
        Invoice.objects.filter(pk=invoice.pk).update(invoice_date=BASE_DAY, issued_at=stamp)
        Payment.objects.filter(invoice=invoice).update(received_at=stamp)
        invoice.invoice_date = BASE_DAY
        invoice.issued_at = stamp

    def _corporate(self, reception: User, branch: Branch, password: str) -> None:
        """Two contracted companies with different price lists, one corporate patient and one
        issued corporate invoice (priced from that company's list)."""
        owner = _owner(password)
        made = {}
        for name, percent in COMPANIES:
            company = Company.objects.filter(name=name).first() or company_service.create_company(
                user=owner,
                values={"name": name, "contact": "حسابات الشركة: 0100 000 0000 (تجريبي)"},
            )
            made[name] = company
            for grade in DoctorGrade.objects.all():
                for code, _n, _c, spec, cons in CATALOGUE:
                    cash = spec if grade.code == "specialist" else cons
                    ProcedurePrice.objects.get_or_create(
                        procedure=Procedure.objects.get(code=code),
                        branch=branch,
                        grade=grade,
                        company=company,
                        effective_from=date(2026, 1, 1),
                        defaults={"amount_pt": cash * percent},  # EGP * percent = piasters
                    )
        nile = made[COMPANIES[0][0]]
        if Patient.objects.filter(company=nile, medical_card_number=DEMO_CARD).exists():
            return
        patient = patient_service.create_patient(
            user=reception,
            data={
                "full_name": "ليلى حسام الدين فؤاد",
                "phone_raw": "0100 555 3321",
                "gender": "female",
                "birth_date": date(1990, 4, 12),
                "source": "DEMO",
                "payer_type": "corporate",
                "company_id": nile.pk,
                "medical_card_number": DEMO_CARD,
            },
        )
        if open_shift_of(reception, branch.pk) is None:
            return
        procs = {p.code: p.pk for p in Procedure.objects.all()}
        draft = invoices.create_draft(
            user=reception,
            patient=patient,
            doctor_id=User.objects.get(employee_id="EMP-4001").pk,
            lines=[
                invoices.LineIn(procedure_id=procs["CONS"]),
                invoices.LineIn(procedure_id=procs["SCALE"]),
            ],
        )
        self._stamp_day(invoices.issue(user=reception, invoice_id=draft.pk))
