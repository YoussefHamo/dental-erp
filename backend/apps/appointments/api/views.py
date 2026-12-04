from __future__ import annotations

from datetime import date

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.appointments import selectors
from apps.appointments.api.serializers import (
    AppointmentCreateSerializer,
    AppointmentUpdateSerializer,
    PostponeSerializer,
    PromoteSerializer,
    StatusSerializer,
    WaitlistCreateSerializer,
    appointment_out,
    schedule_out,
    waitlist_out,
)
from apps.appointments.services import booking, waitlist
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch, ValidationFailed
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.patients.services.patients import get_patient_for_user


def _day(request) -> date:
    raw = request.query_params.get("date", "")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationFailed(
            "date must be YYYY-MM-DD.", field_errors={"date": ["Required."]}
        ) from exc


class ScheduleView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ}
    serializer_class = AppointmentCreateSerializer

    def get(self, request):
        day = _day(request)
        raw = request.query_params.get("branch")
        branch = selectors.branch_for_schedule(
            request.user, int(raw) if raw and raw.isdigit() else None
        )
        if branch is None:
            raise NotFoundInBranch("Not found.")
        return Response(
            schedule_out(branch, day, selectors.day_schedule(request.user, branch, day))
        )


class AppointmentCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPOINTMENTS_WRITE}
    serializer_class = AppointmentCreateSerializer

    def post(self, request):
        data = AppointmentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        patient = get_patient_for_user(request.user, v["patient"])
        appt = booking.create_appointment(
            user=request.user,
            patient=patient,
            doctor_id=v["doctor"],
            start=v["start"],
            end=v["end"],
            reason=v["reason"],
            notes=v["notes"],
            ip=client_ip(request),
        )
        return Response(appointment_out(_reload(request, appt.pk)), status=201)


def _reload(request, pk):
    appt = selectors.appointments_for_user(request.user).filter(pk=pk).first()
    if appt is None:
        raise NotFoundInBranch("Not found.")
    return appt


class AppointmentDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ, "PATCH": P.APPOINTMENTS_WRITE}
    serializer_class = AppointmentUpdateSerializer

    def get(self, request, pk):
        return Response(appointment_out(_reload(request, pk)))

    def patch(self, request, pk):
        appt = _reload(request, pk)
        data = AppointmentUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        if "doctor" in changes:
            changes["doctor_id"] = changes.pop("doctor")
        booking.update_appointment(
            user=request.user, appointment=appt, changes=changes, ip=client_ip(request)
        )
        return Response(appointment_out(_reload(request, pk)))


class AppointmentStatusView(GenericAPIView):
    permission_classes = [RolePermission]
    # Reading rights suffice to reach the view; set_status enforces who may take which step.
    permission_map = {"POST": P.APPOINTMENTS_READ}
    serializer_class = StatusSerializer

    def post(self, request, pk):
        appt = _reload(request, pk)
        data = StatusSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        new = data.validated_data["status"]
        if new == "postponed":
            raise ValidationFailed(
                "Postponing needs a new date and time: use the postpone action.",
                field_errors={"status": ["Use postpone."]},
                code="postpone_needs_new_slot",
            )
        from apps.appointments.models import CLINICAL_STATUSES

        if new not in CLINICAL_STATUSES and not request.user.has_permission_code(
            P.APPOINTMENTS_WRITE
        ):
            from apps.core.errors import PermissionDeniedForRole

            raise PermissionDeniedForRole("Not allowed.", code="permission_denied")
        booking.set_status(user=request.user, appointment=appt, status=new, ip=client_ip(request))
        return Response(appointment_out(_reload(request, pk)))


class AppointmentPostponeView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPOINTMENTS_WRITE}
    serializer_class = PostponeSerializer

    def post(self, request, pk):
        appt = _reload(request, pk)
        data = PostponeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        old, new = booking.postpone(
            user=request.user,
            appointment=appt,
            start=v["start"],
            end=v["end"],
            doctor_id=v.get("doctor"),
            ip=client_ip(request),
        )
        return Response(
            {
                "postponed": appointment_out(_reload(request, old.pk)),
                "replacement": appointment_out(_reload(request, new.pk)),
            },
            status=201,
        )


class WaitlistCreateView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPOINTMENTS_WRITE}
    serializer_class = WaitlistCreateSerializer

    def post(self, request):
        data = WaitlistCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        patient = get_patient_for_user(request.user, v["patient"])
        entry = waitlist.add_to_waitlist(
            user=request.user,
            patient=patient,
            day=v["date"],
            preferred_doctor_id=v.get("preferred_doctor"),
            note=v["note"],
            ip=client_ip(request),
        )
        position = (
            selectors.waitlist_for_user(request.user)
            .filter(
                branch=entry.branch,
                date=entry.date,
                status="waiting",
                created_at__lte=entry.created_at,
            )
            .count()
        )
        return Response(waitlist_out(entry, position), status=201)


def _entry(request, pk):
    entry = selectors.waitlist_for_user(request.user).filter(pk=pk).first()
    if entry is None:
        raise NotFoundInBranch("Not found.")
    return entry


class WaitlistDetailView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"DELETE": P.APPOINTMENTS_WRITE}
    serializer_class = WaitlistCreateSerializer

    def delete(self, request, pk):
        waitlist.remove_from_waitlist(
            user=request.user, entry=_entry(request, pk), ip=client_ip(request)
        )
        return Response(status=204)


class WaitlistPromoteView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.APPOINTMENTS_WRITE}
    serializer_class = PromoteSerializer

    def post(self, request, pk):
        entry = _entry(request, pk)
        data = PromoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        appt = waitlist.promote(
            user=request.user,
            entry=entry,
            doctor_id=v["doctor"],
            start=v["start"],
            end=v["end"],
            reason=v["reason"],
            ip=client_ip(request),
        )
        return Response(appointment_out(_reload(request, appt.pk)), status=201)
