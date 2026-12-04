import re

import pytest
from rest_framework.test import APIClient


def test_health_is_public_and_reports_database(db):
    response = APIClient().get("/api/v1/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert re.fullmatch(r"[0-9a-f]{32}", response["X-Trace-Id"])


def test_unknown_url_is_not_a_traceback(db):
    assert APIClient().get("/api/v1/nope/").status_code == 404


@pytest.mark.parametrize("method", ["post", "patch", "put", "delete"])
def test_health_rejects_writes(db, method):
    assert getattr(APIClient(), method)("/api/v1/health/").status_code in (405, 401, 403)
