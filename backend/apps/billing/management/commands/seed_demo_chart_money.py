"""Demo data for slice 4: completed procedures, a deposit, and an invoice made from the chart.

Run after seed_core, seed_demo_users and seed_demo_billing (make demo does all of it). It only
touches a local database: DEMO_USERS_ENABLED must be 1.
"""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.models import Procedure
from apps.billing.services.advances import take_advance
from apps.billing.services.common import open_shift_of
from apps.billing.services.completed import open_draft_for
from apps.billing.services.invoices import issue
from apps.billing.services.shifts import open_shift
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry, set_entry_status
from apps.core.models import Branch, User
from apps.patients.models import Patient, PayerType

# The chart's seeded types, and the demo billing procedure each one bills as.
LINKS = {
    "composite1": "COMP",
    "composite2": "COMP",
    "composite3": "COMP",
    "composite5": "COMP",
    "cosmetic_filling": "COMP",
    "root_canal": "RCT",
    "crown": "CROWN-ZR",
    "cleaning": "SCALE",
    "extraction": "EXT",
    "other": "CONS",
}


# The chart's own names, so the command works on a clean database: nothing else seeds these.
NAMES = {
    "composite1": "كمبوزيت كلاس 1",
    "composite2": "كمبوزيت كلاس 2",
    "composite3": "كمبوزيت كلاس 3",
    "composite5": "كمبوزيت كلاس 5",
    "cosmetic_filling": "حشو تجميلي",
    "root_canal": "علاج عصب",
    "crown": "تاج",
    "cleaning": "تنظيف جير",
    "extraction": "خلع",
    "other": "أخرى",
}
COLOR = "#2563EB"


class Command(BaseCommand):
    help = "Local demo: chart linked to prices, completed procedures, a deposit, an invoice."

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError("Set DEMO_USERS_ENABLED=1 (never in production).")
        branch = Branch.objects.get(code="MI")
        procedures = {p.code: p for p in Procedure.objects.all()}
        for sort, (code, procedure_code) in enumerate(LINKS.items()):
            procedure = procedures.get(procedure_code)
            if procedure is None:
                continue
            kind, _ = ProcedureType.objects.get_or_create(
                code=code,
                defaults={"name_ar": NAMES[code], "color": COLOR, "sort": sort},
            )
            if kind.billing_procedure_id != procedure.pk:
                kind.billing_procedure = procedure
                kind.save(update_fields=["billing_procedure", "updated_at"])

        doctor = User.objects.filter(role__code="doctor", branches=branch).order_by("pk").first()
        reception = (
            User.objects.filter(role__code="reception", branches=branch).order_by("pk").first()
        )
        if doctor is None or reception is None:
            raise CommandError("Run seed_demo_users first: no doctor or reception user.")

        patient = (
            Patient.objects.filter(payer_type=PayerType.CASH, branch=branch).order_by("pk").first()
        )
        if patient is None:
            raise CommandError("No cash patient in this branch: run the patient seed first.")

        if patient.tooth_entries.filter(status__in=("completed", "completed_outside")).exists():
            self.stdout.write("demo chart money already seeded")
            return

        # The drawer is open before the work is completed: completing a procedure bills it, so the
        # shift has to exist first (Youssef, 5 Dec).
        if open_shift_of(reception, branch.pk) is None:
            open_shift(user=reception, branch_id=branch.pk, opening_float_pt=50_000)

        types = {t.code: t for t in ProcedureType.objects.all()}
        completed = []
        for tooth, type_code, surface in (
            ("16", "composite1", "occlusal"),
            ("26", "root_canal", "whole"),
            ("36", "crown", "whole"),
        ):
            entry = record_entry(
                user=doctor,
                patient=patient,
                dentition="permanent",
                tooth=tooth,
                procedure_type_id=types[type_code].pk,
                surface=surface,
            )
            completed.append(set_entry_status(user=doctor, entry=entry, status="completed"))

        # A deposit before the invoice is issued: it must come off the first invoice after it.
        take_advance(
            user=reception,
            patient=patient,
            method="cash",
            amount_pt=100_000,
            note="دفعة مقدمة قبل بدء العلاج",
        )
        invoice = open_draft_for(patient)
        if invoice is None:
            raise CommandError("The completions made no draft: check the shift and the prices.")
        invoice.notes = "فاتورة من الإجراءات المكتملة"
        invoice.save(update_fields=["notes", "updated_at"])
        issue(user=reception, invoice_id=invoice.pk)
        invoice.refresh_from_db()
        self.stdout.write(
            f"demo chart money ready: {len(completed)} completed, invoice {invoice.number}"
        )
