from __future__ import annotations

import os

from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import Branch, Role, User

# (employee id, full name, role, branch codes). Local demo accounts only.
DEMO_USERS = [
    ("EMP-1042", "منى عبد الله", "reception", ["MI"]),
    ("EMP-2001", "كريم سامي", "branch_manager", ["SM", "NS"]),
    ("EMP-9001", "يوسف محمد", "owner", []),
    ("EMP-3001", "هبة محمود", "accountant", ["MI"]),
    ("EMP-4001", "د. أحمد سمير", "doctor", ["MI"]),
    ("EMP-4002", "د. سلمى حسن", "doctor", ["MI"]),
]


class Command(BaseCommand):
    help = (
        "Create local demo accounts. Needs DEMO_USERS_ENABLED=1 and DEMO_USER_PASSWORD in the "
        "environment. Never run in production."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        if os.environ.get("DEMO_USERS_ENABLED") != "1":
            raise CommandError(
                "Set DEMO_USERS_ENABLED=1 to create demo users (never in production)."
            )
        if os.environ.get("TLS_ENABLED", "1") == "1" and os.environ.get(
            "DJANGO_SETTINGS_MODULE", ""
        ).endswith(".prod"):
            raise CommandError("Refusing to create demo users on a TLS (production-like) setup.")
        password = os.environ.get("DEMO_USER_PASSWORD", "")
        validate_password(password)
        for employee_id, name, role_code, codes in DEMO_USERS:
            user, created = User.objects.get_or_create(
                employee_id=employee_id,
                defaults={"full_name": name, "role": Role.objects.get(code=role_code)},
            )
            if created:
                user.set_password(password)
                user.save()
            user.branches.set(Branch.objects.filter(code__in=codes))
            self.stdout.write(f"{'created' if created else 'kept'} {employee_id} ({role_code})")
