from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0006_advanceuse_remove_advance_advance_applied_sane_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="shift",
            name="review_note",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
    ]
