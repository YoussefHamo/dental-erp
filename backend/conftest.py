from __future__ import annotations

import pytest
from django.core.cache import cache

from apps.core.services.bootstrap import (
    ensure_center_and_branches,
    sync_doctor_grades,
    sync_roles,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def seeded(db):
    ensure_center_and_branches()
    sync_roles()
    # The grades arrive from a data migration, which a truncated database has already lost.
    sync_doctor_grades()


@pytest.fixture
def make_user(seeded):
    from apps.core.models import Role
    from apps.core.tests.factories import UserFactory

    def _make(role: str = "reception", branches: list[str] | None = None, **extra):
        return UserFactory(role=Role.objects.get(code=role), branches=branches or [], **extra)

    return _make
