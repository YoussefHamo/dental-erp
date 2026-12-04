"""Contracted companies (spec 04 "التأمين والشركات المتعاقدة"). A company's price list is rows of
billing.ProcedurePrice that point at it; there is no second price table (MONEY-RULES 23)."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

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


class ApprovalStatus(models.TextChoices):
    """Spec 04: blue sent and waiting, yellow partial, green approved, red rejected."""

    REQUESTED = "requested", "مرسلة"
    APPROVED = "approved", "موافق"
    PARTIAL = "partial", "موافقة جزئية"
    REJECTED = "rejected", "مرفوضة"
    CANCELED = "canceled", "ملغاة"  # taken back before the company answered


class ApprovalRequest(BaseModel):
    """One approval request for one planned procedure (slice 5).

    Reception starts it at planning; the company reviewer decides. The entry's claim colour comes
    from the decision, and the freeze reads it: a rejected procedure is carried by the patient.
    """

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.PROTECT, related_name="approval_requests"
    )
    entry = models.ForeignKey(
        "chart.ToothEntry", on_delete=models.PROTECT, related_name="approval_requests"
    )
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=ApprovalStatus.choices, default=ApprovalStatus.REQUESTED
    )
    # What the company is expected to carry at the prices of the day; 0 while no price applies yet.
    requested_amount_pt = models.BigIntegerField(default=0)
    # The decision: the percent of the gross the company takes and the amount it comes to.
    approved_percent_bp = models.PositiveIntegerField(null=True, blank=True)
    approved_amount_pt = models.BigIntegerField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, default="")
    # Why the company is being asked again after a rejection (MONEY-RULES 35).
    reask_reason = models.CharField(max_length=300, blank=True, default="")
    sent_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "core.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-sent_at", "-pk"]
        constraints = [
            # One open request per procedure: a second one would ask the same company twice.
            models.UniqueConstraint(
                fields=["entry"],
                condition=Q(status="requested", is_deleted=False),
                name="uniq_open_approval",
            ),
            models.CheckConstraint(
                condition=Q(approved_percent_bp__isnull=True) | Q(approved_percent_bp__lte=10_000),
                name="approval_percent_is_a_percent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_id}: {self.status}"
