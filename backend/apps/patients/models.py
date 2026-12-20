"""Minimal Patient model needed for booking and search."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel, Branch


class Patient(BaseModel):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="patients")
    file_number = models.CharField(max_length=32)
    full_name = models.CharField(max_length=200)
    normalized_name = models.CharField(max_length=200, db_index=True)
    phone = models.CharField(max_length=20, db_index=True)
    notes = models.TextField(blank=True)
    source = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["full_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["file_number"],
                condition=Q(is_deleted=False),
                name="uniq_active_patient_file_number",
            )
        ]

    def __str__(self) -> str:
        return f"{self.file_number} - {self.full_name}"
