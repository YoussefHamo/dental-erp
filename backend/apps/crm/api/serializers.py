from __future__ import annotations

from rest_framework import serializers

from apps.core.api.base import StrictSerializer
from apps.crm.models import Channel, ComplaintStatus, Direction, Outcome


class ContactQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField(required=False)
    date = serializers.DateField(required=False)


class ContactCreateSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    channel = serializers.ChoiceField(choices=Channel.choices)
    direction = serializers.ChoiceField(choices=Direction.choices)
    outcome = serializers.ChoiceField(choices=Outcome.choices)
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    branch = serializers.IntegerField(required=False)
    appointment = serializers.IntegerField(required=False, allow_null=True)
    complaint = serializers.IntegerField(required=False, allow_null=True)


class ComplaintQuerySerializer(StrictSerializer):
    branch = serializers.IntegerField(required=False)
    status = serializers.ChoiceField(choices=ComplaintStatus.choices, required=False)


class ComplaintCreateSerializer(StrictSerializer):
    patient = serializers.IntegerField()
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(max_length=200)
    branch = serializers.IntegerField(required=False)


class ComplaintHandleSerializer(StrictSerializer):
    resolution = serializers.CharField(max_length=1000)


def _person(user) -> dict | None:
    if user is None:
        return None
    return {"id": user.pk, "full_name": user.full_name}


def contact_out(row) -> dict:
    return {
        "id": row.pk,
        "branch": {"id": row.branch_id, "code": row.branch.code},
        "patient": {
            "id": row.patient_id,
            "full_name": row.patient.full_name,
            "file_number": row.patient.file_number,
            "phone": row.patient.phone,
        },
        "channel": row.channel,
        "direction": row.direction,
        "outcome": row.outcome,
        "note": row.note,
        "appointment": row.appointment_id,
        "complaint": row.complaint_id,
        "created_by": _person(row.created_by),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def complaint_out(row) -> dict:
    return {
        "id": row.pk,
        "branch": {"id": row.branch_id, "code": row.branch.code},
        "patient": {
            "id": row.patient_id,
            "full_name": row.patient.full_name,
            "file_number": row.patient.file_number,
            "phone": row.patient.phone,
        },
        "channel": row.channel,
        "subject": row.subject,
        "status": row.status,
        "opened_by": _person(row.opened_by),
        "handled_by": _person(row.handled_by),
        "resolution": row.resolution,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "handled_at": row.handled_at.isoformat() if row.handled_at else None,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
    }
