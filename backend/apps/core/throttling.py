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


class LiveThrottle(_ValidatedIdent, UserRateThrottle):
    """The live signal: every open screen asks once every five seconds, so one person with several
    tabs asks more often than a person clicking. Its own scope keeps the five-second beat out of
    the 100 a minute that the rest of the app runs on, while still having a ceiling."""

    scope = "live"


class SearchThrottle(_ValidatedIdent, UserRateThrottle):
    """Patient search: the receptionist's own typing, not one click.

    A search fires on each pause of 250 ms, so a fast typist or a held key asks a few times a
    second, and the ordinary 100 a minute would answer 429 before the server cost ever showed. The
    query is cheap by design (twenty rows, an index), so the ceiling is set well above typing
    speed and still keeps a runaway client bounded."""

    scope = "search"


class AuthRateThrottle(_ValidatedIdent, AnonRateThrottle):
    """Login and token endpoints: 10 requests a minute per IP (SECURITY.md s3)."""

    scope = "auth"
