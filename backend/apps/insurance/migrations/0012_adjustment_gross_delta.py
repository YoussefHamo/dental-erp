"""An adjustment can carry a changed total (Youssef, 7 Dec).

The old rule made the two deltas cancel, so a late answer could only move money between the
company and the patient. An edited total moves the price itself, so the row now says by how much
(gross_delta_pt, zero for every existing row) and the constraint asks the two shares to add up to it.
Existing rows all have deltas that cancel, so they satisfy the new constraint with a zero.
"""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("insurance", "0011_approvalrequest_total_override_pt"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="entryadjustment", name="adjustment_moves_between_the_two"
        ),
        migrations.AddField(
            model_name="entryadjustment",
            name="gross_delta_pt",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddConstraint(
            model_name="entryadjustment",
            constraint=models.CheckConstraint(
                condition=Q(
                    company_share_delta_pt=models.F("gross_delta_pt")
                    - models.F("patient_share_delta_pt")
                ),
                name="adjustment_shares_add_up_to_the_price_change",
            ),
        ),
    ]
