import pytest

from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.core.tests.helpers import logged_in_client


@pytest.fixture
def world(billing_world):  # noqa: F811
    """The billing world (patient, doctor, clients) plus a signed-in doctor."""
    billing_world["c"]["doctor"] = logged_in_client(billing_world["doctor"])
    return billing_world
