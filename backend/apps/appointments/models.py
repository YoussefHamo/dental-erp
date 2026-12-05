"""Doctor availability, appointments and the daily waitlist (spec 04 "المواعيد").

No double-booking is enforced by the database: every active appointment owns one `AppointmentSlot`
row per 15 minutes it covers, and (doctor, slot_start) is unique. Two bookings that overlap
must claim the same slot, so one of them fails with an IntegrityError whatever the interleaving.
This works on any PostgreSQL without extensions (an exclusion constraint would need btree_gist).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import BranchScopedModel

SLOT_MINUTES = 15
ALLOWED_DURATIONS = (15, 30, 45, 60, 90, 120)  # spec 04
DAY_START_HOUR, DAY_END_HOUR = 9, 23  # spec 04: 9 am to 11 pm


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


class DoctorHours(BranchScopedModel):
    """A doctor's usual hours in one branch on one weekday (0 = Monday ... 6 = Sunday)."""

    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)
    clinic_number = models.PositiveSmallIntegerField(null=True, blank=True)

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
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="hours_order"),
            models.CheckConstraint(
                condition=(Q(break_start__isnull=True, break_end__isnull=True))
                | (
                    Q(break_start__isnull=False, break_end__isnull=False)
                    & Q(break_end__gt=F("break_start"))
                    & Q(break_start__gte=F("start_time"))
                    & Q(break_end__lte=F("end_time"))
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
                    & Q(end_time__gt=F("start_time"))
                ),
                name="exception_is_off_or_has_hours",
            ),
        ]


class BranchHours(BranchScopedModel):
    """The branch's opening hours on one weekday (0 = Monday ... 6 = Sunday), spec 05.

    A branch with no rows at all keeps the spec's 9am-to-11pm range, so a fresh install is not
    closed for business. Once it has rows, the weekdays without one are days the branch is shut.
    A doctor's hours must sit inside the branch's hours for that weekday.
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
            models.CheckConstraint(
                condition=Q(close_time__gt=F("open_time")), name="branch_hours_order"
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
