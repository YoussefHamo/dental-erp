"""Strict input and explicit output serializers for appointments, waitlist, and settings."""

from __future__ import annotations

from rest_framework import serializers

from apps.appointments.models import (
    ALLOWED_DURATIONS,
    Appointment,
    AppointmentStatus,
    BranchHours,
    Clinic,
    DoctorSchedule,
)
from apps.core.api.serializers import StrictSerializer


class ClinicOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Clinic
        fields = ["id", "name", "display_order", "is_active"]


class BranchHoursOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = BranchHours
        fields = ["weekday", "is_closed", "open_time", "close_time"]


class DoctorScheduleOutSerializer(serializers.ModelSerializer):
    doctor_name = serializers.CharField(source="doctor.full_name", read_only=True)
    clinic_name = serializers.CharField(source="clinic.name", read_only=True, default=None)

    class Meta:
        model = DoctorSchedule
        fields = [
            "id",
            "doctor",
            "doctor_name",
            "weekday",
            "clinic",
            "clinic_name",
            "start_time",
            "end_time",
            "break_start",
            "break_end",
        ]


class AppointmentOutSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="patient.full_name", read_only=True)
    patient_file_number = serializers.CharField(source="patient.file_number", read_only=True)
    patient_phone = serializers.CharField(source="patient.phone", read_only=True)
    doctor_name = serializers.CharField(source="doctor.full_name", read_only=True)
    clinic_name = serializers.CharField(source="clinic.name", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id",
            "branch",
            "patient",
            "patient_name",
            "patient_file_number",
            "patient_phone",
            "doctor",
            "doctor_name",
            "clinic",
            "clinic_name",
            "starts_at",
            "ends_at",
            "duration_minutes",
            "status",
            "status_label",
            "notes",
            "postponed_to",
        ]


class WaitlistOutSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="entry.id")
    position = serializers.IntegerField()
    patient = serializers.IntegerField(source="entry.patient_id")
    patient_name = serializers.CharField(source="entry.patient.full_name")
    patient_file_number = serializers.CharField(source="entry.patient.file_number")
    patient_phone = serializers.CharField(source="entry.patient.phone")
    doctor = serializers.IntegerField(source="entry.doctor_id", allow_null=True)
    doctor_name = serializers.CharField(
        source="entry.doctor.full_name", allow_null=True, default=None
    )
    wait_date = serializers.DateField(source="entry.wait_date")
    duration_minutes = serializers.IntegerField(source="entry.duration_minutes")
    notes = serializers.CharField(source="entry.notes")
    created_at = serializers.DateTimeField(source="entry.created_at")


class AppointmentCreateSerializer(StrictSerializer):
    branch = serializers.IntegerField(min_value=1)
    patient = serializers.IntegerField(min_value=1)
    doctor = serializers.IntegerField(min_value=1)
    clinic = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.ChoiceField(choices=ALLOWED_DURATIONS)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class AppointmentUpdateSerializer(StrictSerializer):
    doctor = serializers.IntegerField(min_value=1, required=False)
    clinic = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    starts_at = serializers.DateTimeField(required=False)
    duration_minutes = serializers.ChoiceField(choices=ALLOWED_DURATIONS, required=False)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class AppointmentStatusSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=AppointmentStatus.values)
    postponed_to = serializers.DateTimeField(required=False, allow_null=True, default=None)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default=None)


class WaitlistCreateSerializer(StrictSerializer):
    branch = serializers.IntegerField(min_value=1)
    patient = serializers.IntegerField(min_value=1)
    doctor = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    wait_date = serializers.DateField()
    duration_minutes = serializers.ChoiceField(choices=ALLOWED_DURATIONS, default=30)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class WaitlistPromoteSerializer(StrictSerializer):
    doctor = serializers.IntegerField(min_value=1)
    clinic = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.ChoiceField(
        choices=ALLOWED_DURATIONS, required=False, allow_null=True, default=None
    )


class BranchHoursInSerializer(StrictSerializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    is_closed = serializers.BooleanField(default=False)
    open_time = serializers.TimeField(required=False, allow_null=True, default=None)
    close_time = serializers.TimeField(required=False, allow_null=True, default=None)


class ClinicInSerializer(StrictSerializer):
    name = serializers.CharField(max_length=80)
    display_order = serializers.IntegerField(min_value=0, max_value=999, default=0)
    is_active = serializers.BooleanField(default=True)


class DoctorScheduleInSerializer(StrictSerializer):
    doctor = serializers.IntegerField(min_value=1)
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    clinic = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    break_start = serializers.TimeField(required=False, allow_null=True, default=None)
    break_end = serializers.TimeField(required=False, allow_null=True, default=None)
