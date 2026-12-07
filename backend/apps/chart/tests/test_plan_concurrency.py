"""One accepted plan per patient, under real parallel transactions (real threads, real Postgres)."""

from __future__ import annotations

import threading

import pytest
from django.db import connection

from apps.chart.models import PlanStatus, TreatmentPlan
from apps.chart.services import accept_plan, create_plan
from apps.core.errors import DomainError
from apps.patients.models import Patient

pytestmark = pytest.mark.django_db(transaction=True)

# A wall-clock limit on a busy machine, not a money rule: the subject of these tests is what the
# database does with two calls at once, so a slow host must not read as a race. The join is longer
# than the barrier, so a worker that misses the barrier is reported as hung rather than as a crash.
BARRIER_TIMEOUT = 120
JOIN_TIMEOUT = 180


def run_parallel(jobs):
    barrier = threading.Barrier(len(jobs))
    out: list = [None] * len(jobs)

    def worker(i, job):
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            out[i] = (True, job())
        except DomainError as exc:
            out[i] = (False, exc.code)
        except Exception as exc:  # a deadlock or integrity error must fail the test loudly
            out[i] = (False, f"CRASH {type(exc).__name__}: {exc}")
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    [t.start() for t in threads]
    [t.join(timeout=JOIN_TIMEOUT) for t in threads]
    hung = [i for i, o in enumerate(out) if o is None]
    assert not hung, f"worker(s) {hung} did not finish in {JOIN_TIMEOUT}s"
    crashed = [(i, o[1]) for i, o in enumerate(out) if not o[0] and str(o[1]).startswith("CRASH")]
    assert not crashed, (
        "a worker crashed, which is a harness or database failure and not a money result: "
        f"{crashed}"
    )
    return out


def test_run_parallel_names_a_crashed_worker_and_says_it_is_not_a_money_result():
    """A crash inside a worker is a harness failure: the message must not read like a refusal."""

    def boom():
        raise ValueError("the fixture went missing")

    with pytest.raises(AssertionError) as caught:
        run_parallel([boom])
    assert "ValueError" in str(caught.value)
    assert "harness" in str(caught.value)


def make_plan(world, title: str) -> int:
    patient = Patient.objects.get(pk=world["patient"])
    return create_plan(user=world["doctor"], patient=patient, title=title).pk


def accept_job(world, plan_id: int, who: str):
    user = world["users"][who]
    return lambda: accept_plan(user=user, plan=TreatmentPlan.objects.get(pk=plan_id))


def test_two_receptionists_accepting_the_same_plan_record_consent_once(world):
    plan_id = make_plan(world, "خطة واحدة")
    out = run_parallel(
        [accept_job(world, plan_id, "reception"), accept_job(world, plan_id, "manager")]
    )
    assert sorted(o[0] for o in out) == [False, True], out
    assert [o[1] for o in out if not o[0]] == ["plan_not_proposed"]
    assert TreatmentPlan.objects.filter(patient_id=world["patient"], status="accepted").count() == 1


def test_two_plans_accepted_at_once_leave_exactly_one_accepted(world):
    first = make_plan(world, "خطة أ")
    second = make_plan(world, "خطة ب")
    out = run_parallel(
        [accept_job(world, first, "reception"), accept_job(world, second, "manager")]
    )
    assert all(o[0] for o in out), out
    assert TreatmentPlan.objects.filter(patient_id=world["patient"], status="accepted").count() == 1
    statuses = set(
        TreatmentPlan.objects.filter(patient_id=world["patient"]).values_list("status", flat=True)
    )
    assert PlanStatus.SUPERSEDED in statuses
