"""Settings → المواعيد: the branch's week, its clinics, its durations, and a doctor's week.

Every write goes through apps.appointments.services.settings, which refuses rather than warns and
writes nothing on a refusal (spec 05: a change applies to what comes after it).
"""

from __future__ import annotations

from rest_framework import status as http
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.appointments.api import settings_serializers as s
from apps.appointments.models import ALLOWED_DURATIONS, LIVE, RELEASING, TRANSITIONS, Status
from apps.appointments.services import counters as counters_service
from apps.appointments.services import settings as service
from apps.core.api.exception_handler import client_ip
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P


def _clock(value) -> str | None:
    return value.strftime("%H:%M") if value is not None else None


def exception_out(row) -> dict:
    return {
        "id": row.pk,
        "date": row.date.isoformat(),
        "day_off": row.day_off,
        "start_time": _clock(row.start_time),
        "end_time": _clock(row.end_time),
        "note": row.note,
        # The clinic the doctor sits in that date, by name: a counter can only show a doctor whose
        # day names one.
        "clinic": row.clinic_id,
        "clinic_name": row.clinic.name_ar if row.clinic_id else None,
    }


def branch_payload(branch_id: int) -> dict:
    conf = service.settings_for(branch_id)
    return {
        "branch_id": branch_id,
        "hours": [
            {
                "weekday": row["weekday"],
                "open_time": _clock(row["open_time"]),
                "close_time": _clock(row["close_time"]),
                "is_default": row["is_default"],
            }
            for row in service.branch_hours(branch_id)
        ],
        "clinics_count": conf.clinics_count,
        "slot_durations": list(conf.slot_durations),
        "allowed_durations": list(ALLOWED_DURATIONS),
        # The clinics as rows, and the counters grouping them. Both empty on a branch that has not
        # touched them yet, which is every branch until someone names a clinic.
        "clinics": [
            counters_service.clinic_out(row)
            for row in counters_service.clinics_in_branch(branch_id)
        ],
        "counters": [
            counters_service.counter_out(row)
            for row in counters_service.counters_in_branch(branch_id)
        ],
    }


class BranchDoctorsView(GenericAPIView):
    """The doctors assigned to this branch, for the schedule picker."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.SCHEDULE_MANAGE}

    def get(self, request, branch_id):
        service._branch_for(request.user, branch_id)  # 404 outside the caller's branches
        return Response(
            [
                {
                    "id": doctor.pk,
                    "employee_id": doctor.employee_id,
                    "full_name": doctor.full_name,
                    "days": len(service.doctor_hours(doctor.pk, branch_id)),
                }
                for doctor in service.doctors_in_branch(branch_id)
            ]
        )


class BranchScheduleView(GenericAPIView):
    """One read for the whole appointments settings panel of a branch."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.SCHEDULE_MANAGE}

    def get(self, request, branch_id):
        service._branch_for(request.user, branch_id)  # 404 outside the caller's branches
        return Response(branch_payload(branch_id))


class BranchHoursView(GenericAPIView):
    """Replace the branch's week. A weekday left out is a day the branch is shut."""

    permission_classes = [RolePermission]
    permission_map = {"PUT": P.SCHEDULE_MANAGE}
    serializer_class = s.BranchHoursWriteSerializer

    def put(self, request, branch_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        service.set_branch_hours(
            user=request.user,
            branch_id=branch_id,
            days=data.validated_data["days"],
            ip=client_ip(request),
        )
        return Response(branch_payload(branch_id))


class BranchSettingsView(GenericAPIView):
    """The branch's clinic count and the durations it books."""

    permission_classes = [RolePermission]
    permission_map = {"PUT": P.SCHEDULE_MANAGE}
    serializer_class = s.BranchSettingsWriteSerializer

    def put(self, request, branch_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        service.set_branch_settings(
            user=request.user,
            branch_id=branch_id,
            clinics_count=data.validated_data["clinics_count"],
            slot_durations=data.validated_data["slot_durations"],
            ip=client_ip(request),
        )
        return Response(branch_payload(branch_id))


class DoctorWeekView(GenericAPIView):
    """A doctor's usual week in one branch: hours, break and the clinic they sit in that day."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.SCHEDULE_MANAGE, "PUT": P.SCHEDULE_MANAGE}
    serializer_class = s.DoctorHoursWriteSerializer

    def get(self, request, branch_id, doctor_id):
        service._branch_for(request.user, branch_id)  # 404 outside the caller's branches
        return Response(
            {
                "doctor_id": doctor_id,
                "branch_id": branch_id,
                "days": [
                    {
                        "weekday": row["weekday"],
                        "start_time": _clock(row["start_time"]),
                        "end_time": _clock(row["end_time"]),
                        "break_start": _clock(row["break_start"]),
                        "break_end": _clock(row["break_end"]),
                        "clinic_number": row["clinic_number"],
                        "clinic": row["clinic"],
                        "clinic_name": row["clinic_name"],
                    }
                    for row in service.doctor_hours(doctor_id, branch_id)
                ],
                "exceptions": [
                    exception_out(row) for row in service.exceptions_for(doctor_id, branch_id)
                ],
                "branch": branch_payload(branch_id),
            }
        )

    def put(self, request, branch_id, doctor_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        service.set_doctor_hours(
            user=request.user,
            doctor_id=doctor_id,
            branch_id=branch_id,
            days=data.validated_data["days"],
            ip=client_ip(request),
        )
        return Response(
            {
                "doctor_id": doctor_id,
                "branch_id": branch_id,
                "days": [
                    {
                        "weekday": row["weekday"],
                        "start_time": _clock(row["start_time"]),
                        "end_time": _clock(row["end_time"]),
                        "break_start": _clock(row["break_start"]),
                        "break_end": _clock(row["break_end"]),
                        "clinic_number": row["clinic_number"],
                        "clinic": row["clinic"],
                        "clinic_name": row["clinic_name"],
                    }
                    for row in service.doctor_hours(doctor_id, branch_id)
                ],
            }
        )


class DoctorExceptionView(GenericAPIView):
    """A dated change to a doctor's week: a day off, or other hours for that date."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.SCHEDULE_MANAGE}
    serializer_class = s.DoctorExceptionWriteSerializer

    def post(self, request, branch_id, doctor_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = service.set_doctor_exception(
            user=request.user,
            doctor_id=doctor_id,
            branch_id=branch_id,
            date=data.validated_data["date"],
            day_off=data.validated_data["day_off"],
            start_time=data.validated_data.get("start_time"),
            end_time=data.validated_data.get("end_time"),
            note=data.validated_data.get("note", ""),
            clinic=data.validated_data.get("clinic", service.UNSET),
            ip=client_ip(request),
        )
        return Response(exception_out(row), status=http.HTTP_201_CREATED)


class DoctorExceptionDetailView(APIView):
    permission_classes = [RolePermission]
    permission_map = {"DELETE": P.SCHEDULE_MANAGE}

    def delete(self, request, pk):
        service.delete_doctor_exception(user=request.user, exception_id=pk, ip=client_ip(request))
        return Response(status=http.HTTP_204_NO_CONTENT)


class StatusListView(APIView):
    """The eight appointment statuses, read-only.

    They are fixed on purpose: every screen in the system keys on these codes, from the calendar
    colour to the invoice a visit produces, and an editable status list is how a booking system
    breaks quietly. The owner asked for the reason to live here, in the code, where the next
    person to think "let us make them editable" will read it.
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ}

    def get(self, request):
        return Response(
            [
                {
                    "code": code,
                    "name_ar": label,
                    "holds_slot": code in LIVE,
                    "releases_slot": code in RELEASING,
                    "next": sorted(TRANSITIONS.get(code, frozenset())),
                }
                for code, label in Status.choices
            ]
        )


class BranchClinicsView(GenericAPIView):
    """The branch's clinics as rows: read them, or add one."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.SCHEDULE_MANAGE, "POST": P.SCHEDULE_MANAGE}
    serializer_class = s.ClinicWriteSerializer

    def get(self, request, branch_id):
        service._branch_for(request.user, branch_id)  # 404 outside the caller's branches
        return Response(
            [
                counters_service.clinic_out(row)
                for row in counters_service.clinics_in_branch(branch_id)
            ]
        )

    def post(self, request, branch_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = counters_service.create_clinic(
            user=request.user,
            branch_id=branch_id,
            name_ar=data.validated_data["name"],
            ip=client_ip(request),
        )
        return Response(counters_service.clinic_out(row), status=http.HTTP_201_CREATED)


class ClinicDetailView(GenericAPIView):
    """Rename a clinic, or delete one nothing points at."""

    permission_classes = [RolePermission]
    permission_map = {"PATCH": P.SCHEDULE_MANAGE, "DELETE": P.SCHEDULE_MANAGE}
    serializer_class = s.ClinicWriteSerializer

    def patch(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = counters_service.rename_clinic(
            user=request.user,
            clinic_id=pk,
            name_ar=data.validated_data["name"],
            ip=client_ip(request),
        )
        return Response(counters_service.clinic_out(row))

    def delete(self, request, pk):
        counters_service.delete_clinic(user=request.user, clinic_id=pk, ip=client_ip(request))
        return Response(status=http.HTTP_204_NO_CONTENT)


class BranchCountersView(GenericAPIView):
    """The branch's counters: read them, add one, or put them in a new order."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.SCHEDULE_MANAGE, "POST": P.SCHEDULE_MANAGE, "PUT": P.SCHEDULE_MANAGE}
    serializer_class = s.CounterWriteSerializer

    def get(self, request, branch_id):
        service._branch_for(request.user, branch_id)
        return Response(
            [
                counters_service.counter_out(row)
                for row in counters_service.counters_in_branch(branch_id)
            ]
        )

    def post(self, request, branch_id):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = counters_service.create_counter(
            user=request.user,
            branch_id=branch_id,
            name_ar=data.validated_data["name"],
            clinic_ids=data.validated_data.get("clinic_ids") or [],
            ip=client_ip(request),
        )
        return Response(counters_service.counter_out(row), status=http.HTTP_201_CREATED)

    def put(self, request, branch_id):
        data = s.CounterOrderWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        rows = counters_service.reorder_counters(
            user=request.user,
            branch_id=branch_id,
            counter_ids=data.validated_data["counter_ids"],
            ip=client_ip(request),
        )
        return Response([counters_service.counter_out(row) for row in rows])


class CounterDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"PATCH": P.SCHEDULE_MANAGE, "DELETE": P.SCHEDULE_MANAGE}
    serializer_class = s.CounterWriteSerializer

    def patch(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = counters_service.rename_counter(
            user=request.user,
            counter_id=pk,
            name_ar=data.validated_data["name"],
            ip=client_ip(request),
        )
        return Response(counters_service.counter_out(row))

    def delete(self, request, pk):
        counters_service.delete_counter(user=request.user, counter_id=pk, ip=client_ip(request))
        return Response(status=http.HTTP_204_NO_CONTENT)


class CounterClinicsView(GenericAPIView):
    """The clinics in one counter, in the order given. The list replaces what was there."""

    permission_classes = [RolePermission]
    permission_map = {"PUT": P.SCHEDULE_MANAGE}
    serializer_class = s.CounterClinicsWriteSerializer

    def put(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = counters_service.set_counter_clinics(
            user=request.user,
            counter_id=pk,
            clinic_ids=data.validated_data["clinic_ids"],
            ip=client_ip(request),
        )
        return Response(counters_service.counter_out(row))
