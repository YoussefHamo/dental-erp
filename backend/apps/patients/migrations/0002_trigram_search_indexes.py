"""Trigram indexes for the receptionist's partial name and phone search.

The indexes are part of the model state everywhere. They are created in the database only when
the `pg_trgm` extension can be installed (it ships with every PostgreSQL server package and the
official Docker images, and is a trusted extension, so the database owner can create it). A bare
developer database without the contrib package still works, just with sequential scans; CI and
production run `test_trigram_indexes_exist`, which fails if they are missing.
"""

import django.contrib.postgres.indexes
from django.db import migrations

NAMES = {
    "patient_name_trgm": "name_search",
    "patient_phone_trgm": "phone",
    "patient_phone2_trgm": "phone2",
}


def create_indexes(apps, schema_editor):
    with schema_editor.connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        if cur.fetchone() is None:
            return
        cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        for name, column in NAMES.items():
            cur.execute(
                f"CREATE INDEX IF NOT EXISTS {name} ON patients_patient "
                f"USING gin ({column} gin_trgm_ops)"
            )


def drop_indexes(apps, schema_editor):
    with schema_editor.connection.cursor() as cur:
        for name in NAMES:
            cur.execute(f"DROP INDEX IF EXISTS {name}")


class Migration(migrations.Migration):
    dependencies = [("patients", "0001_initial")]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddIndex(
                    model_name="patient",
                    index=django.contrib.postgres.indexes.GinIndex(
                        django.contrib.postgres.indexes.OpClass(column, name="gin_trgm_ops"),
                        name=name,
                    ),
                )
                for name, column in NAMES.items()
            ],
            database_operations=[migrations.RunPython(create_indexes, drop_indexes)],
        )
    ]
