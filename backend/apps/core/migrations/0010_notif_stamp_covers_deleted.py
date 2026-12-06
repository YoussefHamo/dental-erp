"""The notification stamp covers the deleted rows too.

A soft delete writes a newer `updated_at`, so with the deleted rows in the index the stamp moves
forward on a delete instead of backwards. A stamp that could go backwards would tell a client
holding the old one that nothing had changed (reviewer, 6 Dec).
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0009_notification_notif_user_updated")]

    operations = [
        migrations.RemoveIndex(model_name="notification", name="notif_user_updated"),
        migrations.AddIndex(
            model_name="notification",
            index=models.Index(fields=["user", "updated_at"], name="notif_user_updated"),
        ),
    ]
