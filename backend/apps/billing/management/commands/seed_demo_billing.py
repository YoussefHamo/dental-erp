from __future__ import annotations

import os
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.models import DoctorBilling, DoctorGrade, Procedure, ProcedurePrice
from apps.core.management.commands._demo_chart_links import ensure_chart_links
from apps.core.models import Branch, User

# code, Arabic name, category, specialist price EGP, consultant price EGP
CATALOGUE = [
    ("CONS", "كشف واستشارة", "كشف", 150, 300),
    ("COMP", "حشو كومبوزيت", "حشو", 850, 1100),
    ("RCT", "علاج عصب", "عصب", 1600, 2200),
    ("CROWN-ZR", "تاج زيركون", "تركيبات", 3200, 4200),
    ("SCALE", "تنظيف جير", "وقاية", 400, 550),
    ("EXT", "خلع جراحي", "جراحة", 700, 1000),
]


class Command(BaseCommand):
    help = "Create local demo procedures, prices and doctor grades (never in production)."

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError("Set DEMO_USERS_ENABLED=1 (never in production).")
        branch = Branch.objects.get(code="MI")
        for code, name in (("specialist", "أخصائي"), ("consultant", "استشاري")):
            DoctorGrade.objects.get_or_create(
                code=code, defaults={"name_ar": name}
            )  # also in migration 0002
        grades = {g.code: g for g in DoctorGrade.objects.all()}
        for i, doctor in enumerate(User.objects.filter(role__code="doctor").order_by("pk")):
            grade = "consultant" if i % 2 else "specialist"
            DoctorBilling.objects.get_or_create(doctor=doctor, defaults={"grade": grades[grade]})
        for code, name, cat, spec, cons in CATALOGUE:
            proc, _ = Procedure.objects.get_or_create(
                code=code, defaults={"name_ar": name, "category": cat}
            )
            for grade, egp in (("specialist", spec), ("consultant", cons)):
                # One key at a time, and never over a price that is already there: a price in
                # force is the owner's, whatever its date, and a demo has no business repricing
                # the centre's own cash list. A key with no price at all is written - that is the
                # gap this command exists to fill. The second row is the center one (branch NULL)
                # the other five branches inherit; same numbers as Miami so a demo reads
                # coherently.
                for price_branch in (branch, None):
                    if ProcedurePrice.objects.filter(
                        procedure=proc,
                        branch=price_branch,
                        grade=grades[grade],
                        company=None,
                    ).exists():
                        continue
                    ProcedurePrice.objects.create(
                        procedure=proc,
                        branch=price_branch,
                        grade=grades[grade],
                        company=None,
                        effective_from=date(2026, 1, 1),
                        amount_pt=egp * 100,
                    )
        # The chart's types are seeded by a migration, before any of these prices exist, so the
        # link between a type and the price it bills as is made here - the one place both sides
        # are known. Without it every completion fails with "No chart procedure type for CONS".
        linked = ensure_chart_links()
        self.stdout.write(
            "demo billing data ready (dev-only: branch and center prices are seeded); "
            f"{linked} chart types linked to their price"
        )
