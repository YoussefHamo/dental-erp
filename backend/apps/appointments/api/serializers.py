from __future__ import annotations

from rest_framework import serializers

from apps.appointments.models import Status, minutes_text
from apps.core.api.base import StrictSerializer


class ScheduleQuerySerializer(StrictSerializer):
    date = serializers.DateField()
    branch = serializers.IntegerField(required=False)
    # The counter whose clinics the day view draws, or "all". Left out means the person's own
    # shift decides, and the server answers with the counter it applied.
    counter = serializers.CharField(required=False, allow_blank=True)


class AppointmentCreateSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    doctor = serializers.IntegerField()
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    reason = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    # A booking made from the CRM says which desk it came from (docs/spec/crm.md).
    source = serializers.ChoiceField(
        choices=["call_centre", "moderation"], required=False, allow_blank=True, default=""
    )


class AppointmentUpdateSerializer(StrictSerializer):
    doctor = serializers.IntegerField(required=False)
    start = serializers.DateTimeField(required=False)
    end = serializers.DateTimeField(required=False)
    reason = serializers.CharField(max_length=120, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class StatusSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=Status.choices)


class PostponeSerializer(StrictSerializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    doctor = serializers.IntegerField(required=False)


class WaitlistCreateSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    date = serializers.DateField()
    preferred_doctor = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class PromoteSerializer(StrictSerializer):
    doctor = serializers.IntegerField()
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    reason = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


def hhmm(t) -> str | None:
    return t.strftime("%H:%M") if t else None


def appointment_out(a) -> dict:
    return {
        "id": a.pk,
        "patient": {
            "id": a.patient_id,
            "full_name": a.patient.full_name,
            "file_number": a.patient.file_number,
            "phone": a.patient.phone,
        },
        "doctor": {"id": a.doctor_id, "full_name": a.doctor.full_name},
        "branch": {"id": a.branch_id, "code": a.branch.code},
        "start": a.start.isoformat(),
        "end": a.end.isoformat(),
        "reason": a.reason,
        "status": a.status,
        "notes": a.notes,
        "source": a.source,
    }


def waitlist_out(e, position: int) -> dict:
    return {
        "id": e.pk,
        "position": position,
        "patient": {
            "id": e.patient_id,
            "full_name": e.patient.full_name,
            "file_number": e.patient.file_number,
            "phone": e.patient.phone,
        },
        "preferred_doctor": e.preferred_doctor_id,
        "note": e.note,
        "since": e.created_at.isoformat(),
    }


def schedule_out(branch, day, data: dict, counters=None, my_counter_id=None) -> dict:
    window = data["window"]
    return {
        "date": day.isoformat(),
        "branch": {"id": branch.pk, "code": branch.code},
        # The hours the branch trades that day. The calendar draws the day from these and the
        # booking dialog offers only times inside them; a shut day sends null.
        "hours": None
        if window is None
        else {
            "open": minutes_text(window[0]),
            "close": minutes_text(window[1]),
            "is_default": data["hours_default"],
        },
        "doctors": [
            {
                "id": d.pk,
                "full_name": d.full_name,
                "hours": None
                if h is None
                else {
                    "start": hhmm(h["start"]),
                    "end": hhmm(h["end"]),
                    "break_start": hhmm(h["break_start"]),
                    "break_end": hhmm(h["break_end"]),
                    "clinic_number": h["clinic_number"],
                    # The clinic row the day sits in, and its name: the name is what is shown.
                    "clinic": h.get("clinic"),
                    "clinic_name": h.get("clinic_name"),
                },
                # The times this doctor already has an appointment at that day, in ANY branch:
                # the booking form must not offer them, and the POST would refuse them anyway.
                # Times only, no patient and no money.
                "busy": (data.get("busy") or {}).get(d.pk, []),
            }
            for d, h in data["doctors"]
        ],
        # The counter the view is drawn on, and the ones this branch has. A branch with no
        # counters sends an empty list and the view is the whole branch, exactly as before.
        "counter": None
        if data.get("counter") is None
        else {"id": data["counter"].pk, "name": data["counter"].name_ar},
        "counters": counters or [],
        "my_counter_id": my_counter_id,
        # The lengths this branch books: the calendar offers these and nothing else.
        "durations": data["durations"],
        "appointments": [appointment_out(a) for a in data["appointments"]],
        "waiting_count": data["waiting_count"],
        "waiting": [waitlist_out(e, i + 1) for i, e in enumerate(data["waiting"])],
    }
