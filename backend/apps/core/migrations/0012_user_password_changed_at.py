from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    """When the password last changed, so a mobile token minted with the old one stops working.

    Existing rows take the migration's own time: every refresh token issued before this deploy is
    older than that, so it is refused and each phone signs in once more. That is the safe direction
    - the alternative would be treating a token of unknown age as current.
    """

    dependencies = [("core", "0011_user_username")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="password_changed_at",
            field=models.DateTimeField(default=timezone.now),
        ),
    ]
