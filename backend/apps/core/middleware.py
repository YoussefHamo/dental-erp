from __future__ import annotations

import time
import uuid

from django.conf import settings
from django.contrib.auth import SESSION_KEY


class TraceIdMiddleware:
    """Gives every request a trace id, echoed in X-Trace-Id and in every error body."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.trace_id = uuid.uuid4().hex
        response = self.get_response(request)
        response["X-Trace-Id"] = request.trace_id
        return response


class AbsoluteSessionTimeoutMiddleware:
    """A session dies 7 days after login even if it is used every day (SECURITY.md s2)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = request.session
        if SESSION_KEY in session:
            started = session.get("login_at")
            age = settings.SESSION_ABSOLUTE_AGE_SECONDS
            if started is None or time.time() - started > age:
                session.flush()
        return self.get_response(request)
