"""One command that makes a click-through demo: users, patients, schedule, prices, a shift and one
invoice. Synthetic data only. Refuses to run unless DEMO_USERS_ENABLED=1 (and never on a TLS
production-like setup, which seed_demo_users enforces). Safe to run twice."""

from __future__ import annotations

from datetime import date

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.billing.models import Invoice, Procedure
from apps.billing.services import invoices, payments, shifts
from apps.billing.services.common import open_shift_of
from apps.core.management.commands.seed_demo_users import check_demo_allowed
from apps.core.models import Branch, User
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


class Command(BaseCommand):
    help = "Seed a complete local demo (synthetic data). Needs DEMO_USERS_ENABLED=1."

    def handle(self, *args, **options):
        check_demo_allowed()  # first: a refused run must not write anything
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
        call_command("seed_demo_schedule")
        call_command("seed_demo_billing")
        if open_shift_of(reception, branch.pk) is None:
            shifts.open_shift(user=reception, branch_id=branch.pk, opening_float_pt=50_000)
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
        self.stdout.write(
            "demo ready: EMP-1042 reception, EMP-2001 manager, EMP-3001 accountant, "
            "EMP-4001 doctor, EMP-9001 owner (password: DEMO_USER_PASSWORD)"
        )
