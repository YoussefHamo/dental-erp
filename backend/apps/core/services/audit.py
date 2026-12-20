"""Single writer for the append-only AuditLog."""

from __future__ import annotations

from typing import Any

from apps.core.models import AuditLog, Branch, User


def record_audit(
    *,
    actor: User | None,
    action: str,
    resource_type: str,
    resource_id: str | int = "",
    branch: Branch | None = None,
    summary: str = "",
    changes: dict[str, Any] | None = None,
    trace_id: str = "",
    ip_address: str | None = None,
) -> AuditLog:
    return AuditLog.objects.create(
        actor=actor,
        branch=branch,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id != "" else "",
        summary=summary[:255],
        changes=changes or {},
        trace_id=trace_id[:64],
        ip_address=ip_address or None,
    )
