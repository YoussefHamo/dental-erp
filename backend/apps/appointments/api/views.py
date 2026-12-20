"""Appointments, waitlist, and schedule-settings API views."""

from __future__ import annotations

from datetime import datetime

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.appointments.api.serializers import (
    AppointmentCreateSerializer,
    AppointmentOutSerializer,
    AppointmentStatusSerializer,
    AppointmentUpdateSerializer,
    BranchHoursInSerializer,
    BranchHoursOutSerializer,
    ClinicInSerializer,
    ClinicOutSerializer,
    DoctorScheduleInSerializer,
    DoctorScheduleOutSerializer,
    WaitlistCreateSerializer,
    WaitlistOutSerializer,
    WaitlistPromoteSerializer,
)
from apps.appointments.selectors import (
    CAIRO_TZ,
    get_appointment_in_branch,
    get_branch_settings,
    get_day_schedule,
)
from apps.appointments.services.booking import (
    book_appointment,
    change_appointment_status,
    reschedule_appointment,
    soft_delete_appointment,
)
from apps.appointments.services.settings import (
    create_or_update_clinic,
    upsert_branch_hours,
    upsert_doctor_schedule,
)
from apps.appointments.services.waitlist import (
    add_to_waitlist,
    promote_waitlist_entry,
    remove_from_waitlist,
)
from apps.core.params import parse_iso_date, parse_positive_int
from apps.core.permissions import require_permission
from apps.core.permissions_registry import P


def _day_payload(data: dict) -> dict:
    bh = data["branch_hours"]
    return {
        "branch": {
            "id": data["branch"].pk,
            "code": data["branch"].code,
            "name_ar": data["branch"].name_ar,
        },
        "date": data["date"].isoformat(),
        "branch_hours": BranchHoursOutSerializer(bh).data if bh else None,
        "clinics": ClinicOutSerializer(data["clinics"], many=True).data,
        "doctors": [
            {
                "id": item["doctor"].pk,
                "employee_id": item["doctor"].employee_id,
                "full_name": item["doctor"].full_name,
                "schedule": DoctorScheduleOutSerializer(item["schedule"]).data
                if item["schedule"]
                else None,
            }
            for item in data["doctors"]
        ],
        "appointments": AppointmentOutSerializer(data["appointments"], many=True).data,
        "waitlist": WaitlistOutSerializer(data["waitlist"], many=True).data,
        "freed_slots_count": data["freed_slots_count"],
    }


class DayScheduleView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_VIEW)]

    def get(self, request):
        branch_id = parse_positive_int(request.query_params.get("branch"), "branch", required=True)
        assert branch_id is not None
        day = (
            parse_iso_date(request.query_params.get("date"), "date")
            or datetime.now(CAIRO_TZ).date()
        )
        data = get_day_schedule(user=request.user, branch_id=branch_id, day=day)
        return Response(_day_payload(data))


class AppointmentListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [require_permission(P.APPOINTMENTS_BOOK)()]
        return [require_permission(P.APPOINTMENTS_VIEW)()]

    def post(self, request):
        ser = AppointmentCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        appt = book_appointment(
            user=request.user,
            branch_id=d["branch"],
            patient_id=d["patient"],
            doctor_id=d["doctor"],
            clinic_id=d["clinic"],
            starts_at=d["starts_at"],
            duration_minutes=d["duration_minutes"],
            notes=d["notes"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(AppointmentOutSerializer(appt).data, status=status.HTTP_201_CREATED)


class AppointmentDetailView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [require_permission(P.APPOINTMENTS_VIEW)()]
        return [require_permission(P.APPOINTMENTS_BOOK)()]

    def get(self, request, appointment_id: int):
        appt = get_appointment_in_branch(user=request.user, appointment_id=appointment_id)
        return Response(AppointmentOutSerializer(appt).data)

    def patch(self, request, appointment_id: int):
        ser = AppointmentUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        appt = reschedule_appointment(
            user=request.user,
            appointment_id=appointment_id,
            starts_at=d.get("starts_at"),
            duration_minutes=d.get("duration_minutes"),
            doctor_id=d.get("doctor"),
            clinic_id=d.get("clinic"),
            clinic_provided="clinic" in d,
            notes=d.get("notes"),
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(AppointmentOutSerializer(appt).data)

    def delete(self, request, appointment_id: int):
        soft_delete_appointment(
            user=request.user,
            appointment_id=appointment_id,
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AppointmentStatusView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_MANAGE_STATUS)]

    def post(self, request, appointment_id: int):
        ser = AppointmentStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        appt = change_appointment_status(
            user=request.user,
            appointment_id=appointment_id,
            new_status=d["status"],
            postponed_to=d["postponed_to"],
            notes=d["notes"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(AppointmentOutSerializer(appt).data)


class WaitlistCreateView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_BOOK)]

    def post(self, request):
        ser = WaitlistCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        entry = add_to_waitlist(
            user=request.user,
            branch_id=d["branch"],
            patient_id=d["patient"],
            doctor_id=d["doctor"],
            wait_date=d["wait_date"],
            duration_minutes=d["duration_minutes"],
            notes=d["notes"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(
            WaitlistOutSerializer({"entry": entry, "position": 0}).data,
            status=status.HTTP_201_CREATED,
        )


class WaitlistDeleteView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_BOOK)]

    def delete(self, request, entry_id: int):
        remove_from_waitlist(
            user=request.user, entry_id=entry_id, trace_id=getattr(request, "trace_id", "")
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class WaitlistPromoteView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_BOOK)]

    def post(self, request, entry_id: int):
        ser = WaitlistPromoteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        appt = promote_waitlist_entry(
            user=request.user,
            entry_id=entry_id,
            doctor_id=d["doctor"],
            clinic_id=d["clinic"],
            starts_at=d["starts_at"],
            duration_minutes=d["duration_minutes"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(AppointmentOutSerializer(appt).data, status=status.HTTP_201_CREATED)


class BranchSettingsView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_SETTINGS)]

    def get(self, request, branch_id: int):
        data = get_branch_settings(user=request.user, branch_id=branch_id)
        return Response(
            {
                "branch": {
                    "id": data["branch"].pk,
                    "code": data["branch"].code,
                    "name_ar": data["branch"].name_ar,
                },
                "branch_hours": [
                    BranchHoursOutSerializer(h).data
                    if h
                    else {"weekday": i, "is_closed": False, "open_time": None, "close_time": None}
                    for i, h in enumerate(data["branch_hours"])
                ],
                "clinics": ClinicOutSerializer(data["clinics"], many=True).data,
                "doctors": [
                    {"id": d.pk, "employee_id": d.employee_id, "full_name": d.full_name}
                    for d in data["doctors"]
                ],
                "doctor_schedules": DoctorScheduleOutSerializer(
                    data["doctor_schedules"], many=True
                ).data,
            }
        )


class BranchHoursView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_SETTINGS)]

    def put(self, request, branch_id: int):
        ser = BranchHoursInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        hours = upsert_branch_hours(
            user=request.user,
            branch_id=branch_id,
            weekday=d["weekday"],
            is_closed=d["is_closed"],
            open_time=d["open_time"],
            close_time=d["close_time"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(BranchHoursOutSerializer(hours).data)


class BranchClinicsView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_SETTINGS)]

    def post(self, request, branch_id: int):
        ser = ClinicInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        clinic = create_or_update_clinic(
            user=request.user,
            branch_id=branch_id,
            name=d["name"],
            display_order=d["display_order"],
            is_active=d["is_active"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(ClinicOutSerializer(clinic).data, status=status.HTTP_201_CREATED)


class BranchClinicDetailView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_SETTINGS)]

    def patch(self, request, branch_id: int, clinic_id: int):
        ser = ClinicInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        clinic = create_or_update_clinic(
            user=request.user,
            branch_id=branch_id,
            clinic_id=clinic_id,
            name=d["name"],
            display_order=d["display_order"],
            is_active=d["is_active"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(ClinicOutSerializer(clinic).data)


class BranchDoctorScheduleView(APIView):
    permission_classes = [require_permission(P.APPOINTMENTS_SETTINGS)]

    def put(self, request, branch_id: int):
        ser = DoctorScheduleInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        sched = upsert_doctor_schedule(
            user=request.user,
            branch_id=branch_id,
            doctor_id=d["doctor"],
            weekday=d["weekday"],
            clinic_id=d["clinic"],
            start_time=d["start_time"],
            end_time=d["end_time"],
            break_start=d["break_start"],
            break_end=d["break_end"],
            trace_id=getattr(request, "trace_id", ""),
        )
        return Response(DoctorScheduleOutSerializer(sched).data)
