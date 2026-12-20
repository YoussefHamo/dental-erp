"""DRF throttle classes respecting NUM_PROXIES."""

from __future__ import annotations

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class AnonThrottle(AnonRateThrottle):
    scope = "anon"


class UserThrottle(UserRateThrottle):
    scope = "user"


class AuthThrottle(AnonRateThrottle):
    scope = "auth"


class SearchThrottle(UserRateThrottle):
    scope = "search"
