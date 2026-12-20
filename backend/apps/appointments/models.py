"""Appointments models with PostgreSQL ExclusionConstraints preventing double booking."""

from __future__ import annotations

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q, Value

from apps.core.models import BaseModel, Branch, User
from apps.patients.models import Patient


class AppointmentStatus(models.TextChoices):
    """The single approved list of 8 appointment statuses (docs/spec/04-screens-and-modules.md)."""

    BOOKED = "booked", "محجوز"
    CONFIRMED = "confirmed", "مؤكد"
    ARRIVED = "arrived", "وصل"
    IN_PROGRESS = "in_progress", "جاري"
    COMPLETED = "completed", "تم"
    NO_SHOW = "no_show", "لم يحضر"
    CANCELLED = "cancelled", "ملغي"
    POSTPONED = "postponed", "مؤجل"


HOLDING_STATUSES: tuple[str, ...] = (
    AppointmentStatus.BOOKED,
    AppointmentStatus.CONFIRMED,
    AppointmentStatus.ARRIVED,
    AppointmentStatus.IN_PROGRESS,
    AppointmentStatus.COMPLETED,
)

RELEASED_STATUSES: tuple[str, ...] = (
    AppointmentStatus.CANCELLED,
    AppointmentStatus.POSTPONED,
)

ALLOWED_DURATIONS: tuple[int, ...] = (15, 30, 45, 60, 90, 120)


class Clinic(BaseModel):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="clinics")
    name = models.CharField(max_length=80)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "name"],
                condition=Q(is_deleted=False),
                name="uniq_active_clinic_name_per_branch",
            )
        ]

    def __str__(self) -> str:
        return f"{self.branch.code} - {self.name}"


class BranchHours(BaseModel):
    """Working hours per weekday (Python weekday: 0=Monday .. 6=Sunday).

    Missing row means open 24h; close_time=00:00 means end of day (24:00).
    """

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="hours")
    weekday = models.PositiveSmallIntegerField()
    is_closed = models.BooleanField(default=False)
    open_time = models.TimeField(null=True, blank=True)
    close_time = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["weekday"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "weekday"],
                condition=Q(is_deleted=False),
                name="uniq_active_branch_hours_day",
            )
        ]


class DoctorSchedule(BaseModel):
    """Doctor working window and optional break per branch & weekday (0=Monday .. 6=Sunday)."""

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="doctor_schedules")
    doctor = models.ForeignKey(User, on_delete=models.PROTECT, related_name="schedules")
    weekday = models.PositiveSmallIntegerField()
    clinic = models.ForeignKey(
        Clinic, null=True, blank=True, on_delete=models.SET_NULL, related_name="schedules"
    )
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["weekday", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "doctor", "weekday"],
                condition=Q(is_deleted=False),
                name="uniq_active_doctor_schedule_day",
            )
        ]


class Appointment(BaseModel):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="appointments")
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="appointments")
    doctor = models.ForeignKey(User, on_delete=models.PROTECT, related_name="doctor_appointments")
    clinic = models.ForeignKey(
        Clinic, null=True, blank=True, on_delete=models.SET_NULL, related_name="appointments"
    )
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=20,
        choices=AppointmentStatus.choices,
        default=AppointmentStatus.BOOKED,
        db_index=True,
    )
    notes = models.TextField(blank=True)
    postponed_to = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["starts_at", "id"]
        indexes = [
            models.Index(fields=["branch", "starts_at"], name="idx_appt_branch_start"),
        ]
        constraints = [
            ExclusionConstraint(
                name="excl_doctor_appointment_overlap",
                expressions=[
                    ("doctor", RangeOperators.EQUAL),
                    (
                        Func(
                            F("starts_at"),
                            F("ends_at"),
                            Value("[)"),
                            function="tstzrange",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(is_deleted=False, status__in=HOLDING_STATUSES),
            ),
            ExclusionConstraint(
                name="excl_clinic_appointment_overlap",
                expressions=[
                    ("clinic", RangeOperators.EQUAL),
                    (
                        Func(
                            F("starts_at"),
                            F("ends_at"),
                            Value("[)"),
                            function="tstzrange",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(is_deleted=False, clinic__isnull=False, status__in=HOLDING_STATUSES),
            ),
        ]

    def __str__(self) -> str:
        return f"#{self.pk} {self.patient.full_name} @ {self.starts_at.isoformat()}"


class WaitlistStatus(models.TextChoices):
    WAITING = "waiting", "بالانتظار"
    PROMOTED = "promoted", "تم الحجز"
    REMOVED = "removed", "محذوف"


class WaitlistEntry(BaseModel):
    """Per-branch FIFO daily waitlist ordered solely by (created_at, id)."""

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="waitlist_entries")
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="waitlist_entries")
    doctor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="waitlist_entries"
    )
    wait_date = models.DateField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=WaitlistStatus.choices,
        default=WaitlistStatus.WAITING,
        db_index=True,
    )
    promoted_appointment = models.ForeignKey(
        Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["branch", "wait_date", "status"], name="idx_waitlist_branch_day"),
        ]
