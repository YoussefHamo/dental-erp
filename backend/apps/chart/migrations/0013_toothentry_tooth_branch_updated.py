"""The live signal's chart stamp for a branch: the newest chart entry, from the index alone.

Same shape as the appointment stamp: a partial index on (branch, updated_at) over the live rows,
so the five-second question costs one step in an index and nothing else.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("chart", "0012_completed_at")]

    operations = [
        migrations.AddIndex(
            model_name="toothentry",
            index=models.Index(
                condition=models.Q(("is_deleted", False)),
                fields=["branch", "updated_at"],
                name="tooth_branch_updated",
            ),
        ),
    ]
