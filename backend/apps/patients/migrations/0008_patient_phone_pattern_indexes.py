"""Btree pattern indexes on the two phone columns.

A whole phone number typed at reception is a prefix of the stored canonical +20 value, so
`phone LIKE '+20%'` can be answered from a btree index. These need no extension, which is what
makes a full-number search fast on a stock PostgreSQL; the trigram indexes from 0002 remain the
ones that serve partial numbers and names where pg_trgm is installed.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("patients", "0007_patientdocument_preview_bytes")]

    operations = [
        migrations.AddIndex(
            model_name="patient",
            index=models.Index(
                fields=["phone"], name="patient_phone_pat", opclasses=["varchar_pattern_ops"]
            ),
        ),
        migrations.AddIndex(
            model_name="patient",
            index=models.Index(
                fields=["phone2"], name="patient_phone2_pat", opclasses=["varchar_pattern_ops"]
            ),
        ),
    ]
