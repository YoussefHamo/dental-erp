"""The company reviewer works the desk (Youssef, 7 Dec): his role takes reception's rights.

`sync_roles` grants a codename to a role only the first time the system sees that codename, so a
right that already exists in the catalogue is never handed to a role later. Every codename below is
already seeded, which is why the matrix change alone would leave an existing centre's reviewer on
his old eight rights. This migration grants the union once, by codename.

The reviewer's own rights stay: the approval decision, the refund decision, the claims read, the
money edit and the company's contract terms. A branch that removes one of these later keeps it
removed, because this never runs again.

money.own_shift is deliberately not in the list (Youssef, 7 Dec): it narrows every money list to
the shifts the person opened, and the reviewer opens none. Without it his money lists are the
branch's, which is what makes him answerable for every shift's refunds.
"""

from django.db import migrations

REVIEWER_RIGHTS = [
    "appointments.read",
    "appointments.write",
    "approvals.decide",
    "approvals.read",
    "approvals.request",
    "branches.read",
    "chart.read",
    "chart.undo_request",
    "claims.read",
    "companies.pick",
    "companies.read",
    "installments.manage",
    "invoices.read",
    "invoices.write",
    "money.edit",
    "patients.read",
    "patients.write",
    "payments.refund_approve",
    "payments.refund_execute",
    "payments.refund_request",
    "payments.take",
    "plans.accept",
    "plans.read",
    "pricing.read",
    "shifts.manage",
]


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    RolePermission = apps.get_model("core", "RolePermission")
    role = Role.objects.filter(code="insurance_auditor", is_deleted=False).first()
    if role is None:
        return
    RolePermission.objects.bulk_create(
        [RolePermission(role=role, codename=code) for code in REVIEWER_RIGHTS],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_user_password_changed_at"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
