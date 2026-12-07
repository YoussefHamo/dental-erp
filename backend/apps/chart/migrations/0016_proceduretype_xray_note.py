"""The chart's "بحاجة لأشعة" note, a setting per procedure type (Youssef, 7 Dec).

He asked for a small note on the procedure row for عصب، تركيبات، جراحة، زرع, and then asked for it
as a setting he can change per type rather than a list in the code. So the flag lives on the type
and this migration seeds the four he named, matched through each type's billing procedure category
- the only place the chart and the price book agree on what a procedure is.

A warning only: nothing in the chart, the calendar or the money path reads it as a gate.
"""

from django.db import migrations, models

# The categories the centre wants the note on. عصب، تركيبات and جراحة have a procedure type today;
# زرع has none yet, so it is named here and takes the note the moment one is added.
XRAY_CATEGORIES = ["عصب", "تركيبات", "جراحة", "زرع"]


def seed_notes(apps, schema_editor):
    ProcedureType = apps.get_model("chart", "ProcedureType")
    for kind in ProcedureType.objects.filter(is_deleted=False).select_related("billing_procedure"):
        procedure = kind.billing_procedure
        if procedure is not None and procedure.category in XRAY_CATEGORIES:
            ProcedureType.objects.filter(pk=kind.pk).update(xray_note=True)


def clear_notes(apps, schema_editor):
    ProcedureType = apps.get_model("chart", "ProcedureType")
    ProcedureType.objects.update(xray_note=False)


class Migration(migrations.Migration):

    dependencies = [
        ("chart", "0015_chart_stamps_cover_deleted"),
        ("billing", "0014_reversal_without_a_drawer"),
    ]

    operations = [
        migrations.AddField(
            model_name="proceduretype",
            name="xray_note",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(seed_notes, clear_notes),
    ]
