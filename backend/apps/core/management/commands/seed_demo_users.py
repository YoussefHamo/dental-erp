from __future__ import annotations

import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.services.pricing import ensure_billing_row
from apps.core.models import AuditAction, Branch, Role, User
from apps.core.permissions_registry import RoleCode
from apps.core.services.audit import record_audit

# (employee id, sign-in name, full name, role, branch codes). Local demo accounts only.
# The staff sign in by their id. There is no owner here on purpose: the owner's account is the one
# account a real deployment cannot work without, its password is his, and a seed that reset it once
# did exactly that on the live database (Youssef, 8 Dec). seed_owner creates or updates it, and
# this command never touches an account whose role is the owner.
DEMO_USERS = [
    ("EMP-1042", "EMP-1042", "منى عبد الله", "reception", ["MI"]),
    ("EMP-2001", "EMP-2001", "كريم سامي", "branch_manager", ["MI", "SM", "NS"]),
    ("EMP-3001", "EMP-3001", "هبة محمود", "accountant", ["MI"]),
    ("EMP-4001", "EMP-4001", "د. أحمد سمير", "doctor", ["MI"]),
    ("EMP-4002", "EMP-4002", "د. سلمى حسن", "doctor", ["MI"]),
    # The company reviewer (مراجع الشركات): answers approvals. Same demo password as the rest.
    ("EMP-5001", "EMP-5001", "نادر فاروق", "insurance_auditor", ["MI", "SM", "NS"]),
]


DEMO_OWNER_EMPLOYEE_ID = "EMP-CENTRE-OWNER"


def ensure_demo_owner(password: str, *, source: str) -> User:
    """The owner a demo attributes its money to, and never a real one's account.

    seed_demo_users creates no owner: that account belongs to the deployment (seed_owner), its
    password is its holder's, and a seed that reset it once did exactly that on the live database
    (Youssef, 8 Dec). A demo database with no owner at all still needs one to attribute company
    money to, so the seeds share this one creator: the same account, the same name, and a row in
    the change log that says which seed made it. An owner that already exists is returned untouched
    - this never writes anybody's password.
    """
    owner = User.objects.filter(role__code=RoleCode.OWNER.value).order_by("pk").first()
    if owner is not None:
        return owner
    owner = User.objects.create_user(
        employee_id=DEMO_OWNER_EMPLOYEE_ID,
        password=password,
        full_name="مالك المركز التجريبي",
        role=Role.objects.get(code=RoleCode.OWNER.value),
    )
    record_audit(
        action=AuditAction.CREATE,
        actor=owner,
        object_type="core.User",
        object_id=owner.pk,
        after={"password_changed": True, "source": source},
    )
    return owner


def check_demo_allowed() -> str:
    """Shared demo guard: a refused seed_demo writes nothing. Returns the password.

    Two explicit statements are required, and neither is an inference. DEMO_USERS_ENABLED says the
    person means to seed demo accounts; DEMO_DATABASE_CONFIRMED says the database in front of them
    is a demo one. The old guard read TLS_ENABLED and the settings module instead, which is a guess
    about a database rather than a statement about it - and the live centre runs the same settings
    as any other deployment, so the guess was the only thing between a shared seed password and the
    owner's own account (Youssef, 8 Dec). A flag that has to be typed is the thing that cannot be
    right by accident.
    """
    if os.environ.get("DEMO_USERS_ENABLED") != "1":
        raise CommandError("Set DEMO_USERS_ENABLED=1 to create demo users (never in production).")
    if os.environ.get("DEMO_DATABASE_CONFIRMED") != "1":
        raise CommandError(
            "Set DEMO_DATABASE_CONFIRMED=1 to state that this database is a demo one. The seed no "
            "longer infers it from TLS_ENABLED: a setting can be right by accident, a flag is a "
            "decision."
        )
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
        "Create local demo accounts. Needs DEMO_USERS_ENABLED=1, DEMO_DATABASE_CONFIRMED=1 and "
        "DEMO_USER_PASSWORD in the environment, and never touches an owner account."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--allow-owner-accounts",
            action="store_true",
            help=(
                "Also reset an account whose role is the owner. Off by default: a seed must never "
                "be able to overwrite the owner's credentials."
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = check_demo_allowed()
        owner_role = Role.objects.filter(code=RoleCode.OWNER.value).first()
        for employee_id, sign_in, name, role_code, codes in DEMO_USERS:
            existing = User.objects.filter(employee_id=employee_id).first()
            if (
                existing is not None
                and owner_role is not None
                and existing.role_id == owner_role.pk
                and not options["allow_owner_accounts"]
            ):
                self.stdout.write(f"skipped {employee_id}: that account is an owner")
                continue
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
            # Every account this seed writes a password to leaves a row in the change log, the way
            # seed_owner does: a password nobody can account for is how the live owner's went
            # missing (Youssef, 8 Dec).
            record_audit(
                action=AuditAction.CREATE if created else AuditAction.UPDATE,
                actor=user,
                object_type="core.User",
                object_id=user.pk,
                after={"password_changed": True, "source": "seed_demo_users"},
            )
            self.stdout.write(
                f"{'created' if created else 'reset password of'} {employee_id} ({role_code})"
            )
