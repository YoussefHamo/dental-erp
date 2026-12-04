"""Contracted companies (spec 04 "التأمين والشركات المتعاقدة"). A company's price list is rows of
billing.ProcedurePrice that point at it; there is no second price table (MONEY-RULES 23)."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from apps.core.models import BaseModel


class CompanyKind(models.TextChoices):
    """A company is exactly one kind (Youssef, voice 58900725)."""

    PERCENT = "percent", "نسبة من سعر المركز"
    PRICE_LIST = "price_list", "قائمة أسعار خاصة"


class Company(BaseModel):
    name = models.CharField(max_length=120)
    # Percent companies take a share of the center price and have no price list of their own;
    # price-list companies are priced from their own rows. Never both.
    kind = models.CharField(
        max_length=10, choices=CompanyKind.choices, default=CompanyKind.PRICE_LIST
    )
    # Basis points of the center price a percent company carries: 2000 = 20%.
    share_percent_bp = models.PositiveIntegerField(null=True, blank=True)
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
                condition=(
                    Q(
                        kind="percent",
                        share_percent_bp__isnull=False,
                        share_percent_bp__gte=1,
                        share_percent_bp__lte=10000,
                    )
                    | Q(kind="price_list", share_percent_bp__isnull=True)
                ),
                name="company_kind_fields",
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
