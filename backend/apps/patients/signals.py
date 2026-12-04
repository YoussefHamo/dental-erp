"""The file number is immutable. Model.save cannot be overridden in a BranchScopedModel (a guard
test forbids it), so the rule is enforced here, on every save of an existing row."""

from __future__ import annotations

from django.db.models.signals import pre_save
from django.dispatch import receiver

from apps.core.errors import InvariantViolation
from apps.patients.models import Patient


@receiver(pre_save, sender=Patient)
def refuse_file_number_change(sender, instance: Patient, **kwargs) -> None:
    if instance._state.adding or instance.pk is None:
        return
    stored = (
        Patient.all_objects.filter(pk=instance.pk).values_list("file_number", "branch_id").first()
    )
    if stored and stored != (instance.file_number, instance.branch_id):
        raise InvariantViolation(
            "A patient's file number and branch cannot change.", code="file_number_immutable"
        )
