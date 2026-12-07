"""The branch the day opens on, when the person has not named one.

Main, 6 Dec: the counter already comes from the shift they are on, so the branch comes from the
shift they were last on, open or closed. Without it a receptionist who works in SM lands on
whichever branch sorts first - AG - every morning, which is the same defect the counter fix
removed, one level up.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.billing.models import Shift
from apps.billing.tests import conftest as billing_world
from apps.core.models import Branch
from apps.core.selectors import default_branch_for

world = billing_world.world

pytestmark = pytest.mark.django_db


@pytest.fixture
def second(world):
    """A branch the person does not work in, sorting before theirs: AG comes first by code."""
    return Branch.objects.create(
        center=world["branch"].center, code="AA", name_ar="فرع تاني", name_en="Second"
    )


def shift(user, branch, *, opened, closed=None):
    return Shift.objects.create(
        user=user, branch=branch, opened_at=opened, closed_at=closed, opening_float_pt=0
    )


def test_the_branch_of_the_last_shift_wins_even_when_it_is_closed(world, second):
    """Closed is still where they were last: a morning shift that ended still says which branch."""
    user = world["users"]["reception"]
    now = timezone.now()
    shift(
        user,
        second,
        opened=now - timedelta(days=2),
        closed=now - timedelta(days=2) + timedelta(hours=8),
    )
    shift(
        user,
        world["branch"],
        opened=now - timedelta(days=1),
        closed=now - timedelta(days=1) + timedelta(hours=8),
    )

    assert default_branch_for(user) == world["branch"]


def test_an_open_shift_beats_an_older_closed_one(world, second):
    user = world["users"]["reception"]
    now = timezone.now()
    shift(
        user,
        second,
        opened=now - timedelta(days=3),
        closed=now - timedelta(days=3) + timedelta(hours=8),
    )
    shift(user, world["branch"], opened=now - timedelta(hours=2))

    assert default_branch_for(user) == world["branch"]


def test_someone_who_never_opened_a_shift_gets_their_first_assigned_branch(world, second):
    """No shifts at all: the first branch they are assigned to, in the same order the switcher
    lists them - not the one that happens to sort first in the database."""
    user = world["users"]["manager"]
    assert default_branch_for(user) == world["branch"]


def test_the_owner_with_no_shifts_lands_on_their_first_assigned_branch(world):
    """The owner holds every branch, so the answer is the first of those, by code."""
    assert default_branch_for(world["users"]["owner"]) == Branch.objects.order_by("code").first()


def test_a_shift_in_a_branch_they_no_longer_work_in_is_not_the_answer(world, second):
    """History is not a place to land: a shift in a branch outside their scope is skipped."""
    user = world["users"]["reception"]
    shift(user, second, opened=timezone.now() - timedelta(hours=1))

    assert default_branch_for(user) == world["branch"]
