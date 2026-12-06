from __future__ import annotations

import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.services.pricing import ensure_billing_row
from apps.core.models import Branch, Role, User

# (employee id, sign-in name, full name, role, branch codes). Local demo accounts only.
# The staff sign in by their id; the owner signs in by his own name, which is what he asked for,
# and it is Arabic with a space in it on purpose: the field has to take that.
DEMO_USERS = [
    ("EMP-1042", "EMP-1042", "منى عبد الله", "reception", ["MI"]),
    ("EMP-2001", "EMP-2001", "كريم سامي", "branch_manager", ["MI", "SM", "NS"]),
    ("EMP-9001", "يوسف خليل", "يوسف محمد", "owner", []),
    ("EMP-3001", "EMP-3001", "هبة محمود", "accountant", ["MI"]),
    ("EMP-4001", "EMP-4001", "د. أحمد سمير", "doctor", ["MI"]),
    ("EMP-4002", "EMP-4002", "د. سلمى حسن", "doctor", ["MI"]),
    # The company reviewer (مراجع الشركات): answers approvals. Same demo password as the rest.
    ("EMP-5001", "EMP-5001", "نادر فاروق", "insurance_auditor", ["MI", "SM", "NS"]),
]


def check_demo_allowed() -> str:
    """Shared demo guard: a refused seed_demo writes nothing. Returns the password."""
    if os.environ.get("DEMO_USERS_ENABLED") != "1":
        raise CommandError("Set DEMO_USERS_ENABLED=1 to create demo users (never in production).")
    if os.environ.get("TLS_ENABLED", "1") == "1" and os.environ.get(
        "DJANGO_SETTINGS_MODULE", ""
    ).endswith(".prod"):
        raise CommandError("Refusing to create demo users on a TLS (production-like) setup.")
    password = os.environ.get("DEMO_USER_PASSWORD", "")
    if not password:
        raise CommandError("Set DEMO_USER_PASSWORD (at least 10 characters) for the demo accounts.")
    try:
        validate_password(password)
    except ValidationError as exc:
        # A bare ValidationError prints a traceback, which reads as a broken seed rather than an
        # environment that is missing its password. Say what to set instead.
        raise CommandError(f"DEMO_USER_PASSWORD is not usable: {' '.join(exc.messages)}") from exc
    return password


class Command(BaseCommand):
    help = (
        "Create local demo accounts. Needs DEMO_USERS_ENABLED=1 and DEMO_USER_PASSWORD in the "
        "environment. Never run in production."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        password = check_demo_allowed()
        for employee_id, sign_in, name, role_code, codes in DEMO_USERS:
            user, created = User.objects.get_or_create(
                employee_id=employee_id,
                defaults={
                    "username": sign_in,
                    "full_name": name,
                    "role": Role.objects.get(code=role_code),
                },
            )
            # Demo accounts always get the current DEMO_USER_PASSWORD, so a re-created .env
            # never leaves a password nobody knows. The demo guard above makes this safe.
            user.username = sign_in
            user.full_name = name
            user.set_password(password)
            user.save()
            user.branches.set(Branch.objects.filter(code__in=codes))
            if role_code == "doctor":
                # Without a billing row a doctor cannot complete or price (MONEY-RULES 27).
                ensure_billing_row(user)
            self.stdout.write(
                f"{'created' if created else 'reset password of'} {employee_id} ({role_code})"
            )
