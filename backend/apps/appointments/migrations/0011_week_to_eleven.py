"""The centre trades until 11pm (Youssef, 7 Dec).

"Appointment slots run 9am to 8pm. He wants them to 11pm." Nothing in the code caps the day:
validate_times accepts any slot inside the local day up to midnight, set_branch_hours accepts any
closing time, and a test already saves a branch that closes at midnight. So the 8pm on the screens
was the saved week itself - the branch's BranchHours rows and the doctors' DoctorHours rows - and
this raises every one of them that closed earlier than 23:00, in one pass.

A week that already closes at 00:00 (midnight) is past 23:00 and is left alone, and a weekday a
branch never opened stays closed: no row is created here. Reversing does not put the old closing
times back, because nothing recorded them.
"""

from datetime import time

from django.db import migrations

TARGET = time(23, 0)


def raise_the_week(apps, schema_editor):
    BranchHours = apps.get_model("appointments", "BranchHours")
    DoctorHours = apps.get_model("appointments", "DoctorHours")
    # Only a row that opens before the target can be moved to it: a branch or a doctor whose day
    # starts at 23:00 or later would otherwise be given a closing time before its opening one.
    # 00:00 sorts below 23:00 as a clock value but means midnight, the end of the day: it is
    # already later than the target and is excluded.
    midnight = time(0, 0)
    BranchHours.objects.filter(
        close_time__lt=TARGET, open_time__lt=TARGET, close_time__gt=midnight
    ).update(close_time=TARGET)
    DoctorHours.objects.filter(
        end_time__lt=TARGET, start_time__lt=TARGET, end_time__gt=midnight
    ).update(end_time=TARGET)


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0010_appt_stamp_covers_deleted"),
    ]

    operations = [
        migrations.RunPython(raise_the_week, migrations.RunPython.noop),
    ]
