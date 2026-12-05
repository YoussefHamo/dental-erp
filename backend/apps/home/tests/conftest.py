from __future__ import annotations

import pytest

from apps.billing.tests import conftest as billing_world
from apps.core.tests.helpers import logged_in_client

# The home screen reads the same data the billing and appointments screens do, so its tests build
# that world once, in the fixture billing already uses, instead of a second copy of it.
world = billing_world.world


@pytest.fixture
def doctor_client(world):
    return logged_in_client(world["doctor"])
