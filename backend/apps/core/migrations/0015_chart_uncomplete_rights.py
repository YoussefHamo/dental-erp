"""The desk takes a completion back, and a deleted procedure leaves the chart (Youssef, 8 Dec).

Entering completed stays the clinician's call (chart.complete). Leaving completed, and deleting a
recorded procedure outright, is the money side of the same act, so it is its own right:
chart.uncomplete, held by the branch manager, the company reviewer and the accountant. The owner
holds every permission in code and needs no row here.

`sync_roles` grants a codename to a role only the first time the system sees that codename, so the
matrix change alone would leave a live centre's roles without it. This grants it once, by codename,
the same way 0013 and 0014 did. Reverse is a noop for the same reason: a branch that takes a right
away later keeps it away, and this never runs again.
"""

from django.db import migrations

CHART_UNCOMPLETE_ROLES = ["branch_manager", "insurance_auditor", "accountant"]


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    RolePermission = apps.get_model("core", "RolePermission")
    for code in CHART_UNCOMPLETE_ROLES:
        role = Role.objects.filter(code=code, is_deleted=False).first()
        if role is None:
            continue
        RolePermission.objects.get_or_create(role=role, codename="chart.uncomplete")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0014_reviewer_uncomplete_rights"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
