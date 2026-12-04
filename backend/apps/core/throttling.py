"""DRF throttles keyed on a validated client address (see apps.core.net)."""

from __future__ import annotations

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from apps.core.net import client_address


class _ValidatedIdent:
    def get_ident(self, request):
        return client_address(request) or "unknown"


class AnonThrottle(_ValidatedIdent, AnonRateThrottle):
    pass


class UserThrottle(_ValidatedIdent, UserRateThrottle):
    pass


class AuthRateThrottle(_ValidatedIdent, AnonRateThrottle):
    """Login and token endpoints: 10 requests a minute per IP (SECURITY.md s3)."""

    scope = "auth"
