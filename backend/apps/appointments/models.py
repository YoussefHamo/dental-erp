"""Doctor availability, appointments and the daily waitlist (spec 04 "المواعيد").

No double-booking is enforced by the database: every active appointment owns one `AppointmentSlot`
row per 15 minutes it covers, and (doctor, slot_start) is unique. Two bookings that overlap
must claim the same slot, so one of them fails with an IntegrityError whatever the interleaving.
This works on any PostgreSQL without extensions (an exclusion constraint would need btree_gist).
"""

from __future__ import annotations

from datetime import time

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import BranchScopedModel

SLOT_MINUTES = 15
ALLOWED_DURATIONS = (15, 30, 45, 60, 90, 120)  # spec 04
# The whole day is bookable and each branch sets its own opening and closing time (spec 05). The
# window used to be fixed at 9 am to 11 pm, which refused a branch that opened at 7 or traded
# until midnight.
DAY_START_HOUR, DAY_END_HOUR = 0, 24
DAY_MINUTES = DAY_END_HOUR * 60


def open_minutes(value: time) -> int:
    """A stored opening time as minutes since midnight."""
    return value.hour * 60 + value.minute


def close_minutes(value: time) -> int:
    """A stored closing time as minutes since midnight, where 00:00 closes the day at 24:00.

    A branch open 07:00 to 00:00 trades until midnight, not for minus seven hours. The same rule
    covers a doctor's day and a dated exception, so nothing here wraps to the next morning and no
    screen has to guess what a stored 00:00 means.
    """
    return DAY_MINUTES if value == time(0, 0) else value.hour * 60 + value.minute


def minutes_text(minutes: int) -> str:
    """Minutes since midnight back to the "HH:mm" the API speaks. 1440 reads "00:00"."""
    return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"


class Status(models.TextChoices):
    """The only approved list (spec 04); the prototype uses the same eight."""

    BOOKED = "booked", "محجوز"
    CONFIRMED = "confirmed", "مؤكد"
    ARRIVED = "arrived", "وصل"
    PROGRESS = "progress", "جاري"
    DONE = "done", "تم"
    NOSHOW = "noshow", "لم يحضر"
    CANCELLED = "cancelled", "ملغي"
    POSTPONED = "postponed", "مؤجل"


# Statuses that give the slot back to the calendar.
LIVE = frozenset({Status.BOOKED, Status.CONFIRMED, Status.ARRIVED, Status.PROGRESS})
RELEASING = frozenset({Status.CANCELLED, Status.NOSHOW, Status.POSTPONED})

TRANSITIONS: dict[str, frozenset[str]] = {
    Status.BOOKED: frozenset(
        {Status.CONFIRMED, Status.ARRIVED, Status.NOSHOW, Status.CANCELLED, Status.POSTPONED}
    ),
    Status.CONFIRMED: frozenset(
        {Status.ARRIVED, Status.NOSHOW, Status.CANCELLED, Status.POSTPONED}
    ),
    Status.ARRIVED: frozenset({Status.PROGRESS, Status.CANCELLED}),
    Status.PROGRESS: frozenset({Status.DONE}),
    Status.POSTPONED: frozenset({Status.BOOKED, Status.CANCELLED}),  # BOOKED needs a new slot
    Status.DONE: frozenset(),
    Status.NOSHOW: frozenset(),
    Status.CANCELLED: frozenset(),
}
# Moving the visit into the chair or closing it is the clinician's call (spec 03: reception
# cannot mark Completed).
CLINICAL_STATUSES = frozenset({Status.PROGRESS, Status.DONE})


class Clinic(BranchScopedModel):
    """One clinic in one branch (spec 05, and the counters the owner groups them into).

    A clinic used to be nothing but the number on a doctor's hours row. It is a row of its own now
    because two clinics can share a number and only their names tell them apart: "عيادة 1 بيدو" and
    "عيادة 1 كبار" are different places. The name is unique inside a branch so nobody creates the
    same clinic twice; `sort_order` is the order the branch lists them in.
    """

    name_ar = models.CharField(max_length=60)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "name_ar"],
                condition=Q(is_deleted=False),
                name="uniq_live_clinic_name",
            ),
        ]
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name_ar


class Counter(BranchScopedModel):
    """A named group of clinics in one branch: where a person sits, and what the day view opens on.

    The list is a list of clinics, never a range: one clinic can sit in several counters (clinics 1
    and 2 are in the pedo counter and in counter 1), and a clinic may sit in none. A branch with no
    counters is a normal centre and every screen behaves as it did before counters existed.
    """

    name_ar = models.CharField(max_length=60)
    sort_order = models.PositiveSmallIntegerField(default=0)
    clinics = models.ManyToManyField(Clinic, through="CounterClinic", related_name="counters")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "name_ar"],
                condition=Q(is_deleted=False),
                name="uniq_live_counter_name",
            ),
        ]
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name_ar


class CounterClinic(models.Model):
    """One clinic in one counter, in the order the counter lists it. A join row, not a record."""

    counter = models.ForeignKey(Counter, on_delete=models.CASCADE, related_name="rows")
    clinic = models.ForeignKey(Clinic, on_delete=models.PROTECT, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["counter", "clinic"], name="uniq_counter_clinic"),
        ]
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return f"{self.counter_id}:{self.clinic_id}"


class DoctorHours(BranchScopedModel):
    """A doctor's usual hours in one branch on one weekday (0 = Monday ... 6 = Sunday)."""

    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)
    # The number is kept as it was: every screen and every saved week still speaks it, and a
    # branch that never names its clinics sees no change. The row is what a counter groups.
    clinic_number = models.PositiveSmallIntegerField(null=True, blank=True)
    clinic = models.ForeignKey(
        Clinic, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "branch", "weekday"],
                condition=Q(is_deleted=False),
                name="uniq_doctor_hours_day",
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6), name="doctor_hours_weekday"
            ),
            # A day that ends at 00:00 ends at midnight (close_minutes), so 00:00 is a legal end.
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")) | Q(end_time=time(0, 0)),
                name="hours_order",
            ),
            models.CheckConstraint(
                condition=(Q(break_start__isnull=True, break_end__isnull=True))
                | (
                    Q(break_start__isnull=False, break_end__isnull=False)
                    & Q(break_end__gt=F("break_start"))
                    & Q(break_start__gte=F("start_time"))
                    & (Q(end_time=time(0, 0)) | Q(break_end__lte=F("end_time")))
                ),
                name="break_inside_hours",
            ),
        ]


class DoctorException(BranchScopedModel):
    """A dated change to the usual hours: a day off, or different (extra) hours for that date."""

    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    day_off = models.BooleanField(default=False)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True, default="")
    # The clinic the doctor sits in on that date. Without it an extra shift has no clinic and the
    # doctor falls off every counter for the day, which is a booking nobody can see (reviewer, 6 Dec).
    clinic = models.ForeignKey(
        Clinic, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "branch", "date"],
                condition=Q(is_deleted=False),
                name="uniq_doctor_exception_day",
            ),
            models.CheckConstraint(
                condition=Q(day_off=True)
                | (
                    Q(start_time__isnull=False, end_time__isnull=False)
                    & (Q(end_time__gt=F("start_time")) | Q(end_time=time(0, 0)))
                ),
                name="exception_is_off_or_has_hours",
            ),
        ]


class BranchHours(BranchScopedModel):
    """The branch's opening hours on one weekday (0 = Monday ... 6 = Sunday), spec 05.

    A branch with no rows at all is open around the clock, so a fresh install is not closed for
    business. Once it has rows, the weekdays without one are days the branch is shut. A doctor's
    hours must sit inside the branch's hours for that weekday. A closing time of 00:00 means
    midnight at the end of that day (see close_minutes).
    """

    weekday = models.PositiveSmallIntegerField()
    open_time = models.TimeField()
    close_time = models.TimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "weekday"],
                condition=Q(is_deleted=False),
                name="uniq_branch_hours_day",
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6), name="branch_hours_weekday"
            ),
            # 00:00 closes the day at midnight (close_minutes), so it is a legal closing time.
            models.CheckConstraint(
                condition=Q(close_time__gt=F("open_time")) | Q(close_time=time(0, 0)),
                name="branch_hours_order",
            ),
        ]


class BranchSettings(models.Model):
    """What the appointments settings screen owns for one branch (spec 05): how many clinics the
    branch runs, and which booking durations it offers."""

    branch = models.OneToOneField(
        "core.Branch", on_delete=models.CASCADE, related_name="appointment_settings"
    )
    clinics_count = models.PositiveSmallIntegerField(default=13)
    slot_durations = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(clinics_count__gte=1, clinics_count__lte=40), name="clinics_count_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.branch_id}:{self.clinics_count}"


class Appointment(BranchScopedModel):
    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    start = models.DateTimeField()
    end = models.DateTimeField()
    reason = models.CharField(max_length=120, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOOKED)
    notes = models.CharField(max_length=1000, blank=True, default="")
    # Where the booking came from, when it came through the CRM (docs/spec/crm.md): the call
    # centre or moderation. Empty for a booking made at the desk. The person who booked is
    # already recorded as created_by.
    source = models.CharField(max_length=12, blank=True, default="")
    # Set when this visit was postponed: the visit that replaced it. While that one is live the
    # patient must not get this one back, or they would hold two live appointments.
    postponed_to = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="appointment_order"),
        ]
        indexes = [
            models.Index(fields=["branch", "start"], name="appt_branch_start"),
            models.Index(fields=["doctor", "start"], name="appt_doctor_start"),
            # The live signal's one read: the newest change in a branch, from the index alone.
            models.Index(
                fields=["branch", "updated_at"],
                name="appt_branch_updated",
                condition=Q(is_deleted=False),
            ),
        ]


class AppointmentSlot(models.Model):
    """One row per 15 minutes an active appointment occupies. See the module docstring."""

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="slots")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    slot_start = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["doctor", "slot_start"], name="uniq_doctor_slot"),
        ]

    def __str__(self) -> str:
        return f"{self.doctor_id}@{self.slot_start:%Y-%m-%d %H:%M}"


class WaitlistStatus(models.TextChoices):
    WAITING = "waiting", "منتظر"
    BOOKED = "booked", "اتحجز"
    REMOVED = "removed", "اتشال"


class WaitlistEntry(BranchScopedModel):
    """A patient waiting for an opening on one day in one branch. Order is entry time only."""

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    preferred_doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(
        max_length=10, choices=WaitlistStatus.choices, default=WaitlistStatus.WAITING
    )
    appointment = models.ForeignKey(
        Appointment, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "branch", "date"],
                condition=Q(status="waiting"),
                name="uniq_waiting_patient_day",
            ),
        ]
        indexes = [models.Index(fields=["branch", "date", "status"], name="wait_branch_day")]
