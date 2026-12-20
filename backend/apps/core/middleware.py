"""Request trace id, no-store cache headers, and absolute session expiry."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.auth import logout
from django.utils import timezone


class TraceIdMiddleware:
    """Attaches a per-request trace id echoed in X-Trace-Id and error envelopes."""

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        request.trace_id = uuid.uuid4().hex
        response = self.get_response(request)
        response["X-Trace-Id"] = request.trace_id
        return response


class ApiNoStoreMiddleware:
    """Prevents shared reception browsers from caching API responses."""

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "no-store"
        return response


class AbsoluteSessionTimeoutMiddleware:
    """Expires sessions after SESSION_ABSOLUTE_AGE_SECONDS even if actively used."""

    SESSION_KEY = "_session_started_at"

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now_ts = int(timezone.now().timestamp())
            started = request.session.get(self.SESSION_KEY)
            max_age = getattr(settings, "SESSION_ABSOLUTE_AGE_SECONDS", 60 * 60 * 24 * 7)
            if started is None:
                request.session[self.SESSION_KEY] = now_ts
            elif now_ts - int(started) > max_age:
                logout(request)
        return self.get_response(request)
