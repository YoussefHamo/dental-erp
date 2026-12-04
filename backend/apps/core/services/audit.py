"""Append-only audit writes. Call inside the same transaction as the action (SECURITY.md s8)."""

from __future__ import annotations

from typing import Any

from apps.core.models import AuditLog, Branch, User


def record_audit(
    *,
    action: str,
    actor: User | None = None,
    branch: Branch | None = None,
    object_type: str = "",
    object_id: str | int = "",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str = "",
    ip: str | None = None,
) -> AuditLog:
    return AuditLog.objects.create(
        actor=actor,
        role_at_time=actor.role.code if actor is not None else "",
        branch=branch,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        before=before,
        after=after,
        reason=reason,
        ip=ip,
    )
