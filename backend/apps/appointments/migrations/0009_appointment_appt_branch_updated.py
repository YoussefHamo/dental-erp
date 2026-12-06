"""The live signal's one read for a branch: the newest appointment change, from the index alone.

A partial index on (branch, updated_at) over the live rows, so `MAX(updated_at)` for one branch is
a single step in the index instead of a pass over the branch's visits. Every open day view asks
this every five seconds, so it has to cost nothing.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("appointments", "0008_doctor_exception_clinic")]

    operations = [
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(
                condition=models.Q(("is_deleted", False)),
                fields=["branch", "updated_at"],
                name="appt_branch_updated",
            ),
        ),
    ]
