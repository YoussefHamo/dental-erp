"""Payment rows are immutable (MONEY-RULES 12). A signal, because BranchScopedModel forbids a
`save` override."""

from __future__ import annotations

from django.db.models.signals import pre_save
from django.dispatch import receiver

from apps.billing.models import Payment
from apps.core.errors import InvariantViolation


@receiver(pre_save, sender=Payment)
def _payments_are_append_only(sender, instance: Payment, **kwargs) -> None:
    if not instance._state.adding:
        raise InvariantViolation("A payment is never edited.", code="payment_immutable")
