from __future__ import annotations

from rest_framework.generics import ListAPIView

from apps.core.api.base import DefaultPagination
from apps.core.api.serializers import AuditLogOutSerializer
from apps.core.errors import ValidationFailed
from apps.core.models import AuditAction
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.core.selectors import audit_logs_for_user

FILTERS = {"action": "action", "object_type": "object_type", "object_id": "object_id"}


class AuditLogListView(ListAPIView):
    """Read-only. There is no write endpoint for the audit log, by design."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.AUDIT_READ}
    serializer_class = AuditLogOutSerializer
    pagination_class = DefaultPagination

    def get_queryset(self):
        qs = audit_logs_for_user(self.request.user)
        params = self.request.query_params
        action = params.get("action")
        if action:  # empty means "no filter"
            if action not in AuditAction.values:
                raise ValidationFailed(
                    "Unknown action.",
                    code="validation_error",
                    field_errors={"action": ["Unknown action."]},
                )
            qs = qs.filter(action=action)
        for param in ("object_type", "object_id"):
            if value := params.get(param):
                qs = qs.filter(**{FILTERS[param]: value[:64]})
        return qs
