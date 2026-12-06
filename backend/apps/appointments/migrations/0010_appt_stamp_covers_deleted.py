"""The appointment stamp covers the deleted rows too, so a delete moves it forward, not back."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("appointments", "0009_appointment_appt_branch_updated")]

    operations = [
        migrations.RemoveIndex(model_name="appointment", name="appt_branch_updated"),
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(fields=["branch", "updated_at"], name="appt_branch_updated"),
        ),
    ]
