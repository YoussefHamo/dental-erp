from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.appointments import selectors
from apps.appointments.api.serializers import (
    AppointmentCreateSerializer,
    AppointmentUpdateSerializer,
    PostponeSerializer,
    PromoteSerializer,
    ScheduleQuerySerializer,
    StatusSerializer,
    WaitlistCreateSerializer,
    appointment_out,
    schedule_out,
    waitlist_out,
)
from apps.appointments.services import booking, counters, waitlist
from apps.billing.models import Shift
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch, PermissionDeniedForRole, ValidationFailed
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.patients.services.cards import card_warnings
from apps.patients.services.patients import get_patient_for_user


class ScheduleView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ}
    serializer_class = ScheduleQuerySerializer

    def get(self, request):
        query = ScheduleQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        day = query.validated_data["date"]
        branch = selectors.branch_for_schedule(request.user, query.validated_data.get("branch"))
        if branch is None:
            raise NotFoundInBranch("Not found.")
        counter = counters.resolve_counter(
            request.user, branch.pk, query.validated_data.get("counter")
        )
        data = selectors.day_schedule(request.user, branch, day, counter)
        return Response(
            schedule_out(
                branch,
                day,
                data,
                counters=[
                    counters.counter_out(row) for row in counters.counters_in_branch(branch.pk)
                ],
                my_counter_id=counters.shift_counter_id(request.user, branch.pk),
            )
        )


class CounterPickerView(GenericAPIView):
    """The branch's counters, names only, for the shift screen.

    Anyone who can read the day view may see them: the counter is where a person says they are
    sitting when they open a shift, and it grants nothing.
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ}

    def get(self, request):
        raw = request.query_params.get("branch")
        branch = selectors.branch_for_schedule(
            request.user, int(raw) if raw and raw.isdigit() else None
        )
        if branch is None:
            raise NotFoundInBranch("Not found.")
        # The switcher wants "كاونتر 1 · منى", so each counter says whether a drawer is open on it
        # and who stands there (Youssef, 6 Dec). Names and the open shift only, no money.
        open_by_counter = {
            shift.counter_id: shift
            for shift in Shift.objects.filter(
                branch_id=branch.pk, closed_at__isnull=True, counter__isnull=False
            )
            .select_related("user")
            .order_by("opened_at")
        }
        return Response(
            [
                {
                    "id": row.pk,
                    "name": row.name_ar,
                    "open_shift": None
                    if row.pk not in open_by_counter
                    else {
                        "id": open_by_counter[row.pk].pk,
                        "user": {
                            "id": open_by_counter[row.pk].user_id,
                            "full_name": open_by_counter[row.pk].user.full_name,
                        },
                    },
                }
                for row in counters.counters_in_branch(branch.pk)
            ]
        )


PATIENT_APPOINTMENTS_MAX = 200


class PatientAppointmentsView(GenericAPIView):
    """The Appointments tab of the patient file. Another branch's patient is a 404."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.APPOINTMENTS_READ}

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        total, rows = selectors.appointments_of_patient(
            request.user, patient.pk, PATIENT_APPOINTMENTS_MAX
        )
        return Response(
            {
                "count": total,
                "limit": PATIENT_APPOINTMENTS_MAX,
                "results": [appointment_out(a) for a in rows],
            }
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
        source = v.get("source", "")
        if source:
            # A booking stamped as coming from the CRM needs the capability for that channel.
            needed = P.CRM_CALL_CENTRE if source == "call_centre" else P.CRM_MODERATION
            if not request.user.has_permission_code(needed):
                raise PermissionDeniedForRole(
                    "الحجز ده مش من صلاحيتك.", code="crm_channel_not_allowed"
                )
        appt = booking.create_appointment(
            user=request.user,
            patient=patient,
            doctor_id=v["doctor"],
            start=v["start"],
            end=v["end"],
            reason=v["reason"],
            notes=v["notes"],
            source=source,
            ip=client_ip(request),
        )
        out = appointment_out(_reload(request, appt.pk))
        # Warnings, never a refusal: the booking is already made (Youssef, 7 Dec).
        out["warnings"] = card_warnings(patient)
        return Response(out, status=201)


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
    # POST and PATCH both land here: it is one field of one sub-resource, and a client that spells
    # it PATCH must not be answered with a permission error the person cannot act on.
    permission_map = {"POST": P.APPOINTMENTS_READ, "PATCH": P.APPOINTMENTS_READ}
    serializer_class = StatusSerializer

    def patch(self, request, pk):
        return self.post(request, pk)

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
