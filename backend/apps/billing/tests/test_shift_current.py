"""GET /shifts/current/ answers "no open shift" with 204, not a 200 with no body.

A 200 with an empty body is indistinguishable from a failed read in the browser: res.json() throws
and the screen tells the cashier it could not tell whether a shift is open, which after a close is
exactly when she needs to open the next drawer (hosting's rollback, 7 Dec)."""

from __future__ import annotations

import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixture)
from apps.billing.tests.helpers import open_shift

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(billing_world):  # noqa: F811
    return billing_world


def test_no_open_shift_answers_204_with_no_body(world):
    r = world["c"]["reception"].get("/api/v1/shifts/current/")
    assert r.status_code == 204
    assert r.content == b""


def test_an_open_shift_answers_200_with_the_payload(world):
    s = open_shift(world, "reception")
    r = world["c"]["reception"].get("/api/v1/shifts/current/")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == s["id"]
    assert body["closed_at"] is None
