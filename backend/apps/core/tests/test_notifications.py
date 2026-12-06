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


def test_read_all_marks_every_unread_notice_in_one_call(make_user):
    user = make_user("branch_manager", ["MI"])
    other = make_user("doctor", ["MI"])
    for n in range(120):
        Notification.objects.create(user=user, kind="test", title_ar=f"إشعار {n}")
    Notification.objects.create(user=other, kind="test", title_ar="ليس لك")
    client = logged_in_client(user)
    first = client.post("/api/v1/notifications/read-all/")
    assert first.status_code == 200 and first.json() == {"marked": 120}
    # Idempotent, and it never touched the other person's row.
    again = client.post("/api/v1/notifications/read-all/")
    assert again.status_code == 200 and again.json() == {"marked": 0}
    assert Notification.objects.filter(user=user, read_at__isnull=True).count() == 0
    assert Notification.objects.filter(user=other, read_at__isnull=True).count() == 1
    assert client.get("/api/v1/notifications/").json()["unread"] == 0


def test_read_all_needs_a_signed_in_user():
    from rest_framework.test import APIClient

    assert APIClient().post("/api/v1/notifications/read-all/").status_code in (401, 403)


def test_the_list_pages_by_cursor_newest_first_without_repeating_a_row(make_user):
    user = make_user("branch_manager", ["MI"])
    rows = [
        Notification.objects.create(user=user, kind="test", title_ar=f"إشعار {n}")
        for n in range(120)
    ]
    client = logged_in_client(user)
    first = client.get("/api/v1/notifications/").json()
    assert len(first["results"]) == 50
    assert first["results"][0]["id"] == rows[-1].pk  # newest first
    assert first["unread"] == 120
    seen, cursor, pages = [], first["next_cursor"], 1
    seen += [r["id"] for r in first["results"]]
    while cursor:
        page = client.get(f"/api/v1/notifications/?cursor={cursor}").json()
        seen += [r["id"] for r in page["results"]]
        cursor = page["next_cursor"]
        pages += 1
    assert pages == 3 and len(seen) == 120 and len(set(seen)) == 120
    assert seen == [r.pk for r in reversed(rows)]
    # A junk cursor is the first page, never a 500.
    assert client.get("/api/v1/notifications/?cursor=abc").status_code == 200
