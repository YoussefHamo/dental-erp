"""The live signal's chart stamp for one patient: what an open chart asks for.

Main, 6 Dec: a doctor's open chart must never jump because another patient in the branch was
charted, so the chart's question is scoped to the file, not the branch. Same shape as the other
stamps - a partial index on (patient, updated_at) over the live rows, one step in the index.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("chart", "0013_toothentry_tooth_branch_updated")]

    operations = [
        migrations.AddIndex(
            model_name="toothentry",
            index=models.Index(
                condition=models.Q(("is_deleted", False)),
                fields=["patient", "updated_at"],
                name="tooth_patient_updated",
            ),
        ),
    ]
