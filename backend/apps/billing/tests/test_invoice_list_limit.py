"""The invoice list's page is 200, and the endpoint takes one row more so a full page is provable.

The screen warns that older bills are not shown only when the server sends more than a page. If the
endpoint refused 201, the screen could never tell a full page from a branch that holds exactly a
page, and it would either never warn or warn falsely (Youssef, 6 Dec).
"""

from __future__ import annotations

from apps.billing.tests.helpers import open_shift


def test_a_page_plus_one_is_accepted(world):
    open_shift(world)
    r = world["c"]["reception"].get("/api/v1/invoices/?limit=201")
    assert r.status_code == 200, r.json()


def test_anything_larger_is_refused_rather_than_clamped(world):
    open_shift(world)
    r = world["c"]["reception"].get("/api/v1/invoices/?limit=202")
    assert r.status_code == 400, r.json()
    assert "limit" in r.json()["error"]["field_errors"], (
        "the caller is told which field, not given a short list"
    )
