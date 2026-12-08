"""The accountant reads and writes the chart, completes a procedure and takes one back
(Youssef, 8 Dec).

Youssef's words at 07:53: the accountant sees and reads everything normally and edits normally, and
"خليه يكمل كمان" - he completes too. So chart.read, chart.write and chart.complete join the
chart.uncomplete that 0015 already granted; the four together are what the matrix now says for the
role. Completing is still priced on the recorded doctor's grade (MONEY-RULES 27), so a row with no
doctor refuses him with doctor_required rather than pricing on a grade he does not have. The owner
holds every permission in code and needs no row here.

`sync_roles` grants a codename to a role only the first time the system sees that codename, so a
live centre's accountant role would never pick these up from the matrix alone. This grants them
once, by codename, the same way 0013, 0014 and 0015 did. Reverse is a noop for the same reason: a
branch that takes a right away later keeps it away, and this never runs again.
"""

from django.db import migrations

ACCOUNTANT_CHART_RIGHTS = ["chart.read", "chart.write", "chart.complete", "chart.uncomplete"]


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    RolePermission = apps.get_model("core", "RolePermission")
    role = Role.objects.filter(code="accountant", is_deleted=False).first()
    if role is None:
        return
    for codename in ACCOUNTANT_CHART_RIGHTS:
        RolePermission.objects.get_or_create(role=role, codename=codename)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0015_chart_uncomplete_rights"),
    ]

    operations = [
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
