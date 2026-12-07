"""One cheap question, asked by every open screen: has anything in this branch changed?

The day view, the notification bell and the chart screen all ask the same thing on the same
five-second beat, so the answer has to cost almost nothing: for each thing, the newest
`updated_at`, which a partial btree on (branch, updated_at) reads in a single step without
touching a row.

The client keeps the stamps it got last and refetches only the part whose stamp moved. The
sixty-second full poll stays as the net for a signal that never arrives. A save never waits on
this: the writing screen shows its own response, and the stamp exists only to tell the others.
"""

from __future__ import annotations

from datetime import datetime

from django.db.models import Max, QuerySet
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.appointments.models import Appointment
from apps.chart.models import ToothEntry
from apps.core.errors import PermissionDeniedForRole, ValidationFailed
from apps.core.models import Notification
from apps.core.selectors import allowed_branch_ids
from apps.core.throttling import LiveThrottle


def _stamp(queryset: QuerySet) -> datetime | None:
    """The newest `updated_at`, from the index alone. Nothing else about the rows is read.

    The queryset carries the deleted rows too (`all_objects`): a soft delete writes a newer
    `updated_at`, so deleting the newest row of a branch moves the stamp forward, never back. A
    stamp that could go backwards would tell a client holding the old one that nothing changed.
    """
    return queryset.aggregate(stamp=Max("updated_at"))["stamp"]


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_since(raw: str) -> datetime | None:
    """The `since` instant, or None when the caller sent none.

    An unencoded `+00:00` arrives as a space, because a plus in a query string means a space, so
    the space is read back as a plus before parsing. Anything that still does not parse is a 400:
    answering without `changed` would leave the caller believing nothing had moved.
    """
    text = raw.strip()
    if not text:
        return None
    since = parse_datetime(text) or parse_datetime(text.replace(" ", "+"))
    if since is None:
        raise ValidationFailed(
            "since must be an ISO instant, for example 2026-12-06T09:00:00+02:00.",
            code="invalid_since",
        )
    return since


class LiveView(APIView):
    """`GET /live/?branch=1` -> the stamps of the three things a screen watches in that branch.

    With `&since=<iso>` it also answers `changed`: true when any stamp is newer than that instant,
    which is the one-word version for a client that keeps no stamps of its own.
    """

    permission_classes = [IsAuthenticated]
    # Its own scope: the five-second beat would otherwise eat the 100 a minute the app runs on.
    throttle_classes = [LiveThrottle]

    def get(self, request):
        raw_branch = request.query_params.get("branch", "").strip()
        try:
            branch_id = int(raw_branch)
        except ValueError:
            raise PermissionDeniedForRole(
                "No access to that branch.", code="branch_not_allowed"
            ) from None
        if branch_id not in allowed_branch_ids(request.user):
            raise PermissionDeniedForRole("No access to that branch.", code="branch_not_allowed")

        # `patient` narrows the chart stamp to one file: an open chart asks for its own patient,
        # so a doctor's screen never jumps because another patient in the branch was charted.
        chart = ToothEntry.all_objects.filter(branch_id=branch_id)
        raw_patient = request.query_params.get("patient", "").strip()
        if raw_patient:
            try:
                chart = chart.filter(patient_id=int(raw_patient))
            except ValueError:
                raise PermissionDeniedForRole(
                    "No access to that patient.", code="patient_not_allowed"
                ) from None

        stamps = {
            "appointments": _stamp(Appointment.all_objects.filter(branch_id=branch_id)),
            "chart": _stamp(chart),
            "notifications": _stamp(Notification.all_objects.filter(user=request.user)),
        }
        body = {"now": timezone.now().isoformat(), "branch": branch_id}
        body.update({name: _iso(value) for name, value in stamps.items()})

        since = _parse_since(request.query_params.get("since", ""))
        if since is not None:
            if timezone.is_naive(since):
                since = timezone.make_aware(since, timezone.get_current_timezone())
            body["changed"] = any(value is not None and value > since for value in stamps.values())
        return Response(body)
