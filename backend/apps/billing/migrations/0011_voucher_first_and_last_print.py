# The voucher keeps the first print and the last print apart (reviewer, 6 Dec).

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def first_becomes_last(apps, schema_editor):
    """What the old single pair held is the first print and, until someone reprints, the last."""
    RefundRequest = apps.get_model("billing", "RefundRequest")
    RefundRequest.objects.filter(voucher_printed_at__isnull=False).update(
        voucher_first_printed_at=models.F("voucher_printed_at"),
        voucher_first_printed_by=models.F("voucher_printed_by"),
        voucher_last_printed_at=models.F("voucher_printed_at"),
        voucher_last_printed_by=models.F("voucher_printed_by"),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("billing", "0010_refundrequest"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="refundrequest",
            name="voucher_first_printed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="refundrequest",
            name="voucher_first_printed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="refundrequest",
            name="voucher_last_printed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="refundrequest",
            name="voucher_last_printed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(first_becomes_last, migrations.RunPython.noop),
        migrations.RemoveField(model_name="refundrequest", name="voucher_printed_at"),
        migrations.RemoveField(model_name="refundrequest", name="voucher_printed_by"),
    ]
