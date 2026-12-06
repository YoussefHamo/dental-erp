"""The home screen: every number it shows is the number its own screen shows.

The point of these tests is not that the endpoint answers 200. It is that the appointment count
equals what the calendar lists, the collected money equals the shift screen's net column, and the
outstanding equals the invoice screen's remaining - each read back from the endpoint that owns it,
not from a second copy of the arithmetic.
"""

from __future__ import annotations

from datetime import timedelta

from apps.appointments.models import Appointment
from apps.appointments.services.schedule import day_bounds
from apps.billing.models import Invoice, Payment, Shift
from apps.billing.services.common import today_cairo
from apps.billing.tests.helpers import issued, open_shift, pay
from apps.core.models import Branch, Role
from apps.core.tests.factories import UserFactory
from apps.core.tests.helpers import logged_in_client
from apps.home import selectors
from apps.patients.models import Patient

OPEN = {"booked", "confirmed", "arrived", "progress"}


def pt(text: str) -> int:
    """EGP text back to piasters, the way the screens print it."""
    whole, _, cents = text.partition(".")
    return int(whole) * 100 + int((cents or "0").ljust(2, "0"))


def visit(world, day, hour, status="booked", doctor=None, patient=None, minutes=30):
    start, _ = day_bounds(day)
    start = start + timedelta(hours=hour)
    return Appointment.objects.create(
        branch=world["branch"],
        patient_id=patient or world["patient"],
        doctor=doctor or world["doctor"],
        start=start,
        end=start + timedelta(minutes=minutes),
        status=status,
        reason="كشف",
    )


def home(client, day=None):
    url = "/api/v1/home/" if day is None else f"/api/v1/home/?date={day}"
    r = client.get(url)
    assert r.status_code == 200, r.json()
    return r.json()


def test_the_numbers_are_the_ones_their_own_screens_show(world):
    day = today_cairo()
    open_shift(world)
    inv = issued(world, lines=[{"procedure": world["procs"]["FILL"], "quantity": 1}])
    assert pay(world, inv["id"], 50_000, method="cash").status_code < 300
    assert pay(world, inv["id"], 10_000, method="card", reference="VISA-9").status_code < 300
    visit(world, day, 10, status="confirmed")
    visit(world, day, 11, status="done")
    visit(world, day, 12, status="cancelled")

    data = home(world["c"]["owner"], day)
    assert data["view"] == "team"

    # The calendar's own list for that branch and day.
    schedule = (
        world["c"]["owner"].get(f"/api/v1/schedule/?date={day}&branch={world['branch'].pk}").json()
    )
    assert data["appointments"]["total"] == len(schedule["appointments"]) == 3
    assert data["appointments"]["by_status"] == {
        "booked": 0,
        "confirmed": 1,
        "arrived": 0,
        "progress": 0,
        "done": 1,
        "noshow": 0,
        "cancelled": 1,
        "postponed": 0,
    }
    # Confirmed is the only visit still open; done and cancelled are shut.
    assert data["appointments"]["pending"] == 1

    # The shift screen's own net, method by method, for the drawer that took the money.
    shifts = (
        world["c"]["owner"]
        .get(f"/api/v1/shifts/?branch={world['branch'].pk}&date_from={day}&date_to={day}")
        .json()["results"]
    )
    assert len(shifts) == 1
    shift = shifts[0]
    shift_net = sum(pt(v["net"]) for v in shift["by_method"].values())
    assert pt(data["money"]["collected"]) == shift_net == 60_000
    assert pt(data["money"]["cash"]) == pt(shift["by_method"]["cash"]["net"]) == 50_000

    # The invoice screen's own remaining on that day's issued invoices.
    rows = world["c"]["owner"].get("/api/v1/invoices/?status=issued&limit=200").json()
    mine = [r for r in rows if r["invoice_date"] == day.isoformat()]
    assert len(mine) == data["money"]["invoices_issued"] == 1
    assert pt(data["money"]["outstanding"]) == sum(pt(r["remaining"]) for r in mine) == 25_000

    # One visit was closed, so one patient was seen; the fixture registered one patient today.
    assert data["appointments"]["patients"] == {"seen": 1, "new": 1}


def test_the_owner_sees_every_branch_and_a_manager_only_their_own(world):
    day = today_cairo()
    start, _ = day_bounds(day)
    sm = Branch.objects.get(code="SM")
    sm_shift = Shift.objects.create(branch=sm, user=world["users"]["reception2"], opened_at=start)
    sm_patient = Patient.objects.create(
        branch=sm,
        file_number="SM-000001",
        full_name="سلمى محمود",
        name_search="سلمى محمود",
        phone_raw="0100 000 0000",
        phone="+201000000000",
        gender="female",
    )
    sm_invoice = Invoice.objects.create(
        branch=sm,
        number="SM-000001",
        patient=sm_patient,
        doctor=world["doctor"],
        shift=sm_shift,
        status="issued",
        invoice_date=day,
        gross_pt=100_000,
        total_pt=100_000,
    )
    Payment.objects.create(
        branch=sm,
        invoice=sm_invoice,
        shift=sm_shift,
        kind="payment",
        method="cash",
        amount_pt=40_000,
        received_at=start + timedelta(hours=1),
    )
    visit(world, day, 9, status="confirmed")

    owner = home(world["c"]["owner"], day)
    assert owner["scope"]["all_branches"] is True
    assert {b["code"] for b in owner["branches"]} >= {"MI", "SM"}
    sm_row = next(b for b in owner["branches"] if b["code"] == "SM")
    assert pt(sm_row["collected"]) == 40_000
    assert pt(owner["money"]["collected"]) == 40_000  # nothing was taken in MI that day
    assert owner["appointments"]["total"] == 1

    manager = home(world["c"]["manager"], day)
    assert manager["scope"]["all_branches"] is False
    assert [b["code"] for b in manager["branches"]] == ["MI"]
    assert pt(manager["money"]["collected"]) == 0
    assert manager["appointments"]["total"] == 1

    # The accountant holds invoices.read but not appointments.read: money, no calendar. Their
    # branch is MI, so the SM takings are not theirs to see.
    accountant = home(world["c"]["accountant"], day)
    assert accountant["appointments"] is None
    assert [b["code"] for b in accountant["branches"]] == ["MI"]
    assert pt(accountant["money"]["collected"]) == 0


def test_a_doctor_sees_their_own_column_and_never_money(world, doctor_client):
    day = today_cairo()
    open_shift(world)
    inv = issued(world)
    assert pay(world, inv["id"], 50_000).status_code < 300
    # Both visits sit at the start of the day: "its hour has passed" has to be true whenever this
    # runs, and a fixed 10:00 is still ahead of the clock through the small hours of the morning.
    first = visit(world, day, 0, status="done")
    second = visit(world, day, 0, status="confirmed")
    elsewhere = visit(world, day, 0, status="booked", doctor=world["consultant"])

    data = home(doctor_client, day)
    assert data["view"] == "own"
    assert data["money"] is None
    assert data["appointments"]["total"] == 2
    assert [r["id"] for r in data["appointments"]["rows"]] == [first.pk, second.pk]
    assert elsewhere.pk not in [r["id"] for r in data["appointments"]["rows"]]
    assert data["appointments"]["by_status"]["done"] == 1
    assert data["appointments"]["pending"] == 1
    # The confirmed visit's hour has passed by the time this test runs: it is late, so it is not
    # counted as still to come, and the next patient is still that visit.
    assert data["appointments"]["overdue"] == 1
    assert data["appointments"]["upcoming"] == 0
    assert data["appointments"]["next"][0]["id"] == second.pk
    assert data["appointments"]["next"][0]["patient"]["full_name"]
    # The branch's money that day is not in the payload in any form.
    assert data["branches"][0]["collected"] is None


def test_a_role_with_no_operational_rights_gets_a_real_screen(world):
    """Warehouse holds branches.read and nothing else. The home still renders: the branches they
    may see, and no number they have no right to."""
    day = today_cairo()
    client = logged_in_client(UserFactory(role=Role.objects.get(code="warehouse"), branches=["MI"]))

    data = home(client, day)
    assert data["view"] == "basic"
    assert data["appointments"] is None
    assert data["money"] is None
    assert [b["code"] for b in data["branches"]] == ["MI"]
    assert data["branches"][0]["appointments"] == 0
    assert data["branches"][0]["collected"] is None


def test_the_day_can_be_changed_and_defaults_to_today(world):
    today = today_cairo()
    visit(world, today, 10, status="confirmed")
    past = today - timedelta(days=1)

    assert home(world["c"]["owner"])["date"] == today.isoformat()
    assert home(world["c"]["owner"], today)["appointments"]["total"] == 1
    yesterday = home(world["c"]["owner"], past)
    assert yesterday["date"] == past.isoformat()
    assert yesterday["appointments"]["total"] == 0
    assert yesterday["appointments"]["next"] == []


def test_what_is_still_ahead_and_what_has_gone_past(world):
    """Pinned clock at noon: a booked 09:00 visit is late, an arrived 11:00 visit is not, and
    neither of them is counted as still to come."""
    day = today_cairo()
    start, _ = day_bounds(day)
    noon = start + timedelta(hours=12)
    visit(world, day, 9, status="booked")
    visit(world, day, 11, status="arrived")
    visit(world, day, 15, status="confirmed")

    data = selectors.home_for(world["users"]["owner"], day, now=noon)
    a = data["appointments"]
    assert (a["pending"], a["overdue"], a["upcoming"]) == (3, 1, 2)


def test_the_next_list_is_the_visits_still_open_after_the_clock(world):
    """Pinned clock at noon: which visits are still ahead does not depend on when the suite runs."""
    day = today_cairo()
    start, _ = day_bounds(day)
    noon = start + timedelta(hours=12)
    visit(world, day, 9, status="done")
    visit(world, day, 10, status="cancelled")
    visit(world, day, 11, status="confirmed")
    for hour in range(13, 19):
        visit(world, day, hour, status="booked")

    data = selectors.home_for(world["users"]["owner"], day, now=noon)
    upcoming = data["appointments"]["next"]
    assert len(upcoming) == 5
    assert all(a["status"] in OPEN for a in upcoming)
    assert [a["start"] for a in upcoming] == sorted(a["start"] for a in upcoming)
    # The 11:00 visit is still open but its hour is behind the clock: not "next".
    assert all(a["start"] > noon.isoformat() for a in upcoming)


def test_a_branch_asks_for_its_own_day_and_a_quiet_branch_says_zero(world):
    """The shell's branch is a question to the server: figures are that branch's, a branch with
    nothing that day answers zero rather than another branch's numbers, and a branch the person
    may not see is refused."""
    day = today_cairo()
    start, _ = day_bounds(day)
    sm = Branch.objects.get(code="SM")
    sm_shift = Shift.objects.create(branch=sm, user=world["users"]["reception2"], opened_at=start)
    sm_patient = Patient.objects.create(
        branch=sm,
        file_number="SM-000002",
        full_name="منى علي",
        name_search="منى علي",
        phone_raw="0100 000 0001",
        phone="+201000000001",
        gender="female",
    )
    sm_invoice = Invoice.objects.create(
        branch=sm,
        number="SM-000002",
        patient=sm_patient,
        doctor=world["doctor"],
        shift=sm_shift,
        status="issued",
        invoice_date=day,
        gross_pt=100_000,
        total_pt=100_000,
    )
    Payment.objects.create(
        branch=sm,
        invoice=sm_invoice,
        shift=sm_shift,
        kind="payment",
        method="cash",
        amount_pt=40_000,
        received_at=start + timedelta(hours=1),
    )
    visit(world, day, 9, status="confirmed")
    visit(world, day, 10, status="confirmed")
    owner = world["c"]["owner"]
    quiet = Branch.objects.exclude(pk__in=[sm.pk, world["branch"].pk]).first()

    def for_branch(b):
        r = owner.get(f"/api/v1/home/?date={day}&branch={b.pk}")
        assert r.status_code == 200, r.json()
        return r.json()

    mi = for_branch(world["branch"])
    assert mi["appointments"]["total"] == 2
    assert pt(mi["money"]["collected"]) == 0
    assert [b["code"] for b in mi["branches"]] == [world["branch"].code]
    assert mi["scope"]["all_branches"] is False

    smd = for_branch(sm)
    assert smd["appointments"]["total"] == 0
    assert pt(smd["money"]["collected"]) == 40_000
    assert smd["money"]["invoices_issued"] == 1

    q = for_branch(quiet)
    assert q["appointments"]["total"] == 0
    assert pt(q["money"]["collected"]) == 0
    assert q["money"]["invoices_issued"] == 0

    # Without the parameter it is still every branch.
    assert home(owner, day)["appointments"]["total"] == 2
    # A manager may not ask for a branch that is not theirs.
    r = world["c"]["manager"].get(f"/api/v1/home/?date={day}&branch={sm.pk}")
    assert r.status_code == 400
