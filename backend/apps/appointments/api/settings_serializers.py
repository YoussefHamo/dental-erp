"""Request bodies for the appointment settings (spec 05: ساعات العمل، العيادات، المدد)."""

from __future__ import annotations

from rest_framework import serializers


class BranchHoursDaySerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    open_time = serializers.TimeField()
    close_time = serializers.TimeField()


class BranchHoursWriteSerializer(serializers.Serializer):
    days = BranchHoursDaySerializer(many=True, allow_empty=True)


class BranchSettingsWriteSerializer(serializers.Serializer):
    clinics_count = serializers.IntegerField(min_value=1, max_value=40)
    slot_durations = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class DoctorHoursDaySerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    break_start = serializers.TimeField(required=False, allow_null=True)
    break_end = serializers.TimeField(required=False, allow_null=True)
    clinic_number = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=40
    )
    # The clinic the doctor sits in that day, by id. Absent means "leave the link as it is"; null
    # means "no clinic". This is the only writer of DoctorHours.clinic in the product.
    clinic = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class DoctorHoursWriteSerializer(serializers.Serializer):
    days = DoctorHoursDaySerializer(many=True, allow_empty=True)


class DoctorExceptionWriteSerializer(serializers.Serializer):
    date = serializers.DateField()
    day_off = serializers.BooleanField(default=False)
    start_time = serializers.TimeField(required=False, allow_null=True)
    end_time = serializers.TimeField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)
    # The clinic the doctor sits in on that date. An extra shift with no clinic is a shift no
    # counter can show.
    clinic = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class ClinicWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)


class CounterWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    clinic_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )


class CounterClinicsWriteSerializer(serializers.Serializer):
    clinic_ids = serializers.ListField(
        child=serializers.IntegerField(), allow_empty=False
    )


class CounterOrderWriteSerializer(serializers.Serializer):
    counter_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
