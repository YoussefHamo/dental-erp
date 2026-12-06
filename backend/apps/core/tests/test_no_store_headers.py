"""Nothing a signed-in person reads is left in the browser's cache (SECURITY.md s2, s11).

A reception PC is shared and changes hands between shifts. Django and DRF set no caching header, so
a browser is free to keep a patient's page on disk and show it to the next person who presses Back.
Every /api/ answer now says `no-store`: the record stays on the server, where the session is
checked. Static files are nginx's and keep their long cache (test_nginx_cache.py).
"""

from __future__ import annotations

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.core.middleware import ApiNoStoreMiddleware
from apps.core.tests.helpers import logged_in_client

pytestmark = pytest.mark.django_db


def test_a_public_api_answer_is_not_stored():
    response = APIClient().get("/api/v1/health/")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"


def test_a_patients_page_is_not_stored(make_user):
    client = logged_in_client(make_user("reception", ["MI"]))
    response = client.get("/api/v1/patients/")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"


def test_a_refusal_is_not_stored_either():
    """A 404 is still an answer about this system; it is not cached either."""
    response = APIClient().get("/api/v1/nope/")
    assert response.status_code == 404
    assert response["Cache-Control"] == "no-store"


def test_the_middleware_leaves_a_non_api_path_alone():
    """The frontend's own files are nginx's to cache; only /api/ is marked here."""
    middleware = ApiNoStoreMiddleware(lambda request: HttpResponse("ok"))
    response = middleware(RequestFactory().get("/assets/index-abc123.js"))
    assert "Cache-Control" not in response
