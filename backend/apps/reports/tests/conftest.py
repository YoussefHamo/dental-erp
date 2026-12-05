from __future__ import annotations

import pytest

from apps.billing.tests import conftest as billing_world
from apps.core.tests.helpers import logged_in_client

# Reports read the same rows the billing screens do, so the tests use the world billing builds.
world = billing_world.world


@pytest.fixture
def doctor_client(world):
    return logged_in_client(world["doctor"])
