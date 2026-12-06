from django.db import migrations, models
from django.db.models.functions import Lower


def fill_usernames(apps, schema_editor):
    """Every existing account keeps signing in exactly as it did: its sign-in name is its id."""
    User = apps.get_model("core", "User")
    for user in User.objects.filter(username="").iterator():
        user.username = user.employee_id
        user.save(update_fields=["username"])


class Migration(migrations.Migration):
    dependencies = [("core", "0010_notif_stamp_covers_deleted")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="username",
            field=models.CharField(default="", max_length=64),
            preserve_default=False,
        ),
        migrations.RunPython(fill_usernames, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(Lower("username"), name="uniq_user_username_ci"),
        ),
    ]
