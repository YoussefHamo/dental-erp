"""Audit rows keep full before/after snapshots. Who may read which fields back is decided here, so
a role that reaches the audit log (audit.read) still cannot read clinical content through it."""

from __future__ import annotations

from typing import Any

from apps.core.permissions_registry import P

# object_type -> (permission needed to read these fields, the fields).
GUARDED_FIELDS: dict[str, tuple[str, frozenset[str]]] = {
    "patient": (
        P.PATIENTS_MEDICAL,
        frozenset(
            {
                "allergies",
                "chronic_conditions",
                "current_medication",
                "is_pregnant",
                "is_smoker",
                "medical_notes",
            }
        ),
    ),
}


def redact(object_type: str, snapshot: dict[str, Any] | None, user) -> dict[str, Any] | None:
    guarded = GUARDED_FIELDS.get(object_type)
    if snapshot is None or guarded is None or user.has_permission_code(guarded[0]):
        return snapshot
    return {k: v for k, v in snapshot.items() if k not in guarded[1]}
