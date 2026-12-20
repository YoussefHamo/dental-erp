from __future__ import annotations

import secrets

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import Branch, RoleCode, User
from apps.core.services.bootstrap import ensure_center_and_branches


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def seeded(db) -> dict[str, Branch]:
    ensure_center_and_branches()
    return {b.code: b for b in Branch.objects.all()}


@pytest.fixture
def make_user(seeded):
    seq = {"n": 0}

    def _make(
        *,
        role: str = RoleCode.RECEPTION,
        branches: list[str] | None = None,
        password: str | None = None,
        employee_id: str | None = None,
        username: str = "",
        full_name: str = "مستخدم تجريبي (DEMO)",
    ) -> tuple[User, str]:
        seq["n"] += 1
        pw = password or secrets.token_urlsafe(12)
        emp = employee_id or f"EMP-T{seq['n']:04d}"
        user = User.objects.create_user(
            employee_id=emp,
            password=pw,
            full_name=full_name,
            role=role,
            username=username,
        )
        if branches:
            user.branches.set([seeded[code] for code in branches])
        return user, pw

    return _make


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def auth_client():
    def _client(user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    return _client
