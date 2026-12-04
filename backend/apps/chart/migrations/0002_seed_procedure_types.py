"""The procedure types and colours the chart starts with (spec 04). Editable in settings."""

from django.db import migrations

TYPES = [
    ("composite1", "كمبوزيت كلاس 1", "#2563EB"),
    ("composite2", "كمبوزيت كلاس 2", "#7C3AED"),
    ("composite3", "كمبوزيت كلاس 3", "#059669"),
    ("composite5", "كمبوزيت كلاس 5", "#DC2626"),
    ("root_canal", "علاج عصب", "#D97706"),
    ("cosmetic_filling", "حشو تجميلي", "#0891B2"),
    ("extraction", "خلع", "#6B7280"),
    ("crown", "تاج", "#B45309"),
    ("cleaning", "تنظيف جير", "#65A30D"),
    ("other", "إجراء آخر", "#4B5563"),
]


def seed(apps, schema_editor):
    ProcedureType = apps.get_model("chart", "ProcedureType")
    for sort, (code, name_ar, color) in enumerate(TYPES):
        ProcedureType.objects.get_or_create(
            code=code, defaults={"name_ar": name_ar, "color": color, "sort": sort}
        )


def unseed(apps, schema_editor):
    ProcedureType = apps.get_model("chart", "ProcedureType")
    ProcedureType.objects.filter(code__in=[c for c, _, _ in TYPES]).delete()


class Migration(migrations.Migration):
    dependencies = [("chart", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
