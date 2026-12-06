"""The seeded day's size: the cancellations sit on top of the day's count, not inside it.

Main, 6 Dec: "600 live appointments plus the cancelled ones on top, not 600 including them" - so a
600 day holds 600 appointments a person can act on, and the cancelled ones are the number beside it.
"""

from apps.appointments.models import Status
from apps.core.management.commands.seed_demo_day import CANCELLED_SHARE, _status_for


def test_a_live_index_is_never_cancelled():
    for live in (1, 7, 200, 600):
        assert all(_status_for(i, live) != Status.CANCELLED for i in range(live))


def test_the_cancelled_ones_come_after_the_day_and_are_not_counted_in_it():
    live = 600
    assert _status_for(live - 1, live) != Status.CANCELLED
    assert _status_for(live, live) == Status.CANCELLED
    assert _status_for(live + 11, live) == Status.CANCELLED


def test_the_day_is_its_count_plus_the_cancellations_on_top():
    live = 600
    cancelled = round(live * CANCELLED_SHARE)
    assert cancelled == 12  # 2% of the live count, on top: 612 rows, 600 of them live
    statuses = [_status_for(i, live) for i in range(live + cancelled)]
    assert len(statuses) == live + cancelled
    assert sum(1 for s in statuses if s != Status.CANCELLED) == live
    assert sum(1 for s in statuses if s == Status.CANCELLED) == cancelled
