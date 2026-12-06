"""Demo data for slice 4: completed procedures, a deposit, and an invoice made from the chart.

Run after seed_core, seed_demo_users and seed_demo_billing (make demo does all of it). It only
touches a local database: DEMO_USERS_ENABLED must be 1.
"""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.models import Invoice, InvoiceStatus
from apps.billing.services.advances import take_advance
from apps.billing.services.common import first_counter_id, open_shift_of
from apps.billing.services.shifts import open_shift
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry, set_entry_status
from apps.core.management.commands._demo_chart_links import ensure_chart_links
from apps.core.models import Branch, User
from apps.patients.models import Patient, PayerType


class Command(BaseCommand):
    help = "Local demo: chart linked to prices, completed procedures, a deposit, an invoice."

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError("Set DEMO_USERS_ENABLED=1 (never in production).")
        branch = Branch.objects.get(code="MI")
        ensure_chart_links()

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
            # The branch's counters exist by now (ensure_demo_clinics ran first), so the drawer
            # needs one (MONEY-RULES 38).
            open_shift(
                user=reception,
                branch_id=branch.pk,
                opening_float_pt=50_000,
                counter_id=first_counter_id(branch),
            )

        # A deposit before the bill exists: it must come off the first bill issued after it
        # (MONEY-RULES 31: the first invoice issued after it takes it, oldest deposit first).
        # It has to come before the completions, because a completion issues its own bill at
        # the moment the work is marked done (Youssef, 6 Dec).
        # own bill at the moment the work is marked done (Youssef, 6 Dec).
        take_advance(
            user=reception,
            patient=patient,
            method="cash",
            amount_pt=100_000,
            note="دفعة مقدمة قبل بدء العلاج",
        )

        before_ids = set(
            Invoice.objects.filter(patient=patient, status=InvoiceStatus.ISSUED).values_list(
                "pk", flat=True
            )
        )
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

        # One numbered bill per completion, on the branch rather than on a drawer. The first one
        # carries the deposit.
        bills = list(
            Invoice.objects.filter(patient=patient, status=InvoiceStatus.ISSUED)
            .exclude(pk__in=before_ids)
            .order_by("pk")
        )
        if len(bills) != len(completed):
            raise CommandError(
                f"{len(completed)} completions issued {len(bills)} bills: check the chart links."
            )
        first = bills[0]
        first.notes = "فاتورة من الإجراءات المكتملة"
        first.save(update_fields=["notes", "updated_at"])
        self.stdout.write(
            "demo chart money ready: "
            f"{len(completed)} completed, bills {', '.join(b.number for b in bills)}"
        )
