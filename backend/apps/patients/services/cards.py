"""The card expiry warning (Youssef, 7 Dec).

A card's expiry is a warning and nothing more. It never refuses a booking, never changes a price
and never moves money: the patient in the chair is not the payer's paperwork, and a stale card is
a conversation at the desk, not a closed door.
"""

from __future__ import annotations

from django.utils import timezone

from apps.patients.models import Patient


def card_warnings(patient: Patient) -> list[dict]:
    """What the desk should hear about this patient's card right now. Empty when there is none."""
    expiry = patient.card_expiry
    if expiry is None or expiry >= timezone.localdate():
        return []
    payer = patient.company.name if patient.company_id else ""
    return [
        {
            "code": "card_expired",
            "message_ar": (
                f"كارت {payer} منتهي في {expiry.isoformat()}"
                if payer
                else f"كارت التأمين منتهي في {expiry.isoformat()}"
            ),
        }
    ]
