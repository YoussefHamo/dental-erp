"""A person reads their own notices, and only their own (spec 03)."""

from __future__ import annotations

import pytest

from apps.core.models import Notification
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db


def test_another_users_notification_is_a_404_not_an_ok(make_user):
    owner = make_user("branch_manager", ["MI"])
    other = make_user("doctor", ["MI"])
    mine = Notification.objects.create(user=owner, kind="test", title_ar="إشعار", body_ar="")
    outsider = logged_in_client(other)
    r = outsider.post(f"/api/v1/notifications/{mine.pk}/read/")
    assert r.status_code == 404
    mine.refresh_from_db()
    assert mine.read_at is None
    # The owner reads it, and reading it again stays 200 and keeps the first timestamp.
    own = logged_in_client(owner)
    assert own.post(f"/api/v1/notifications/{mine.pk}/read/").status_code == 200
    mine.refresh_from_db()
    first = mine.read_at
    assert first is not None
    assert own.post(f"/api/v1/notifications/{mine.pk}/read/").status_code == 200
    mine.refresh_from_db()
    assert mine.read_at == first
