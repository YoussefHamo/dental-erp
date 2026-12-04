"""Contracted companies (spec 04 "التأمين والشركات المتعاقدة"). A company's price list is rows of
billing.ProcedurePrice that point at it; there is no second price table (MONEY-RULES 23)."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from apps.core.models import BaseModel


class Company(BaseModel):
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    contract_start = models.DateField(null=True, blank=True)
    contract_end = models.DateField(null=True, blank=True)
    contact = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"), condition=Q(is_deleted=False), name="uniq_live_company_name"
            ),
            models.CheckConstraint(
                condition=Q(contract_start__isnull=True)
                | Q(contract_end__isnull=True)
                | Q(contract_end__gte=F("contract_start")),
                name="company_contract_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return self.name
