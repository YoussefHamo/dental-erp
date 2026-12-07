"""The company reviewer finishes a procedure and takes one back (Youssef, 7 Dec).

The un-complete is one step: the reviewer completes, and he reverses a completion directly, with
the reversal line beside the original, nothing deleted, and who and when recorded. That needs three
rights reception does not hold, so 0013's union could not carry them: chart.write, chart.complete
and chart.undo_direct.

`sync_roles` grants a codename to a role only the first time the system sees that codename, so the
matrix change alone would leave an existing centre's reviewer without these. This grants them once,
by codename, the same way 0013 did. Reverse is a noop for the same reason: a branch that takes a
right away later keeps it away, and this never runs again.
"""

from django.db import migrations

REVIEWER_UNCOMPLETE_RIGHTS = [
    "chart.complete",
    "chart.undo_direct",
    "chart.write",
]


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    RolePermission = apps.get_model("core", "RolePermission")
    role = Role.objects.filter(code="insurance_auditor", is_deleted=False).first()
    if role is None:
        return
    RolePermission.objects.bulk_create(
        [RolePermission(role=role, codename=code) for code in REVIEWER_UNCOMPLETE_RIGHTS],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0013_reviewer_desk_rights"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
