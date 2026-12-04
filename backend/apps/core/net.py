"""Client address handling. The only code that turns request headers into an IP."""

from __future__ import annotations

import ipaddress


def _valid(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_address(request) -> str | None:
    """The address DRF derives from X-Forwarded-For (counting NUM_PROXIES from the right), but
    only if it is a real IP. A forged or malformed value falls back to the socket peer, and to
    None if that is not an IP either. The result is safe for an inet column and a cache key."""
    from rest_framework.throttling import BaseThrottle

    http = getattr(request, "_request", request)
    return _valid(BaseThrottle().get_ident(request)) or _valid(http.META.get("REMOTE_ADDR"))
