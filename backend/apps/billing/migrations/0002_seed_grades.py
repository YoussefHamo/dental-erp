from django.db import migrations


def seed(apps, schema_editor):
    Grade = apps.get_model("billing", "DoctorGrade")
    for sort, (code, name) in enumerate([("specialist", "أخصائي"), ("consultant", "استشاري")]):
        Grade.objects.get_or_create(code=code, defaults={"name_ar": name, "sort": sort})


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
