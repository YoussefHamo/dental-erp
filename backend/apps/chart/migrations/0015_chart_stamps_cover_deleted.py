"""The chart stamps cover the deleted rows too, so a delete moves them forward, not back."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("chart", "0014_toothentry_tooth_patient_updated")]

    operations = [
        migrations.RemoveIndex(model_name="toothentry", name="tooth_branch_updated"),
        migrations.AddIndex(
            model_name="toothentry",
            index=models.Index(fields=["branch", "updated_at"], name="tooth_branch_updated"),
        ),
        migrations.RemoveIndex(model_name="toothentry", name="tooth_patient_updated"),
        migrations.AddIndex(
            model_name="toothentry",
            index=models.Index(fields=["patient", "updated_at"], name="tooth_patient_updated"),
        ),
    ]
