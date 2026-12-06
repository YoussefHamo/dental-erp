"""The one owner account a real deployment cannot start without.

`seed_core` builds the centre, the branches and the roles but no people, and `seed_demo_users`
refuses to run on a production-like setup on purpose. The owner is the exception: a real
deployment has exactly one account it cannot work without, so this command creates it, or brings
the existing one up to date, and touches nothing else. It finds the owner by the owner role, not
by an id, so running it twice updates one account instead of making a second.

Passwords are validated normally. --allow-owner-password-exception is an explicit one-account
bootstrap override, authorized by the owner's Telegram messages 66801507 and 66804680 on
2026-12-06. It does not change any normal password creation, reset or change validator.
"""

from __future__ import annotations

import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.core.models import AuditAction, Role, User
from apps.core.permissions_registry import RoleCode
from apps.core.services.audit import record_audit


class Command(BaseCommand):
    help = (
        "Create or update the single owner account. The password is read from OWNER_PASSWORD and "
        "is validated unless the explicit one-owner exception flag is passed."
    )

    def add_arguments(self, parser):
        parser.add_argument("--allow-owner-password-exception", action="store_true")
        parser.add_argument("--username", required=True, help="Sign-in name, stored as typed.")
        parser.add_argument("--full-name", required=True, help="The name the screens show.")
        parser.add_argument(
            "--employee-id",
            default="OWNER",
            help="Staff id, used only when the account is created (default: OWNER).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("OWNER_PASSWORD", "")
        if not password:
            raise CommandError("Set OWNER_PASSWORD for the owner account.")
        username = (options["username"] or "").strip()
        full_name = (options["full_name"] or "").strip()
        if not username or not full_name or len(username) > 64 or len(full_name) > 120:
            raise CommandError("--username and --full-name cannot be empty.")

        owner_role = Role.objects.filter(code=RoleCode.OWNER.value).first()
        if owner_role is None:
            raise CommandError("Run seed_core first: there is no owner role yet.")
        owners = User.objects.select_for_update().filter(role=owner_role)
        if owners.count() > 1:
            raise CommandError("More than one owner exists; choose the account explicitly first.")
        owner = owners.first()
        others = User.objects.all() if owner is None else User.objects.exclude(pk=owner.pk)
        if others.filter(
            Q(username__iexact=username)
            | Q(employee_id__iexact=username)
            | Q(email__iexact=username)
        ).exists():
            raise CommandError(f"Another account already signs in as {username}.")

        created = owner is None
        if owner is None:
            code = (options["employee_id"] or "").strip().upper()
            if not code or len(code) > 32:
                raise CommandError("--employee-id cannot be empty.")
            if others.filter(
                Q(employee_id__iexact=code) | Q(username__iexact=code) | Q(email__iexact=code)
            ).exists():
                raise CommandError(f"Another account already has the id {code}.")
            owner = User(employee_id=code, role=owner_role)

        owner.username = username
        owner.full_name = full_name
        if not options["allow_owner_password_exception"]:
            try:
                validate_password(password, owner)
            except ValidationError as exc:
                raise CommandError("Owner password does not meet the normal policy.") from exc
        owner.set_password(password)
        owner.must_change_password = False
        owner.save()
        record_audit(
            action=AuditAction.CREATE if created else AuditAction.UPDATE,
            actor=owner,
            object_type="core.User",
            object_id=owner.pk,
            after={
                "owner_bootstrap": True,
                "password_changed": True,
                "password_policy_exception": options["allow_owner_password_exception"],
            },
        )
        state = "created" if created else "updated"
        self.stdout.write(f"{state} the owner {owner.username} ({owner.employee_id})")
