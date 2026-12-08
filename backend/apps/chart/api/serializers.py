from __future__ import annotations

from rest_framework import serializers

from apps.billing.money import fmt_egp
from apps.chart import services as chart_services
from apps.chart.models import (
    Dentition,
    ProcedureStatus,
    ProcedureType,
    Surface,
    ToothCondition,
    ToothConditionRow,
    ToothEntry,
    TreatmentPlan,
    UndoStatus,
)
from apps.core.api.base import StrictSerializer
from apps.insurance.services.approvals import claim_band, claim_status_of, entry_money


class EntryCreateSerializer(serializers.Serializer):
    dentition = serializers.ChoiceField(choices=Dentition.choices)
    tooth = serializers.CharField(max_length=2)
    procedure_type = serializers.IntegerField()
    surface = serializers.ChoiceField(choices=Surface.choices, required=False)
    status = serializers.ChoiceField(choices=ProcedureStatus.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    plan = serializers.IntegerField(required=False, allow_null=True)
    # The visit the chart was opened from (Youssef, 5 Dec). Only a visit this user may see is
    # accepted, under the calendar's own rule.
    appointment = serializers.IntegerField(required=False, allow_null=True)
    # A repeat of the same procedure on the same tooth: the doctor was told a previous approval
    # exists and chose to ask again, so the entry and its request are created together.
    ask_approval = serializers.BooleanField(required=False, default=False)


class UndoCreateSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, allow_blank=True, default="")


class UndoDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "refuse"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class EntryStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ProcedureStatus.choices)
    # Why the status moved. Required when leaving a completion that carries company money (the undo
    # path demands one) and kept on the audit row either way (Youssef, 07:53).
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class ToothConditionSerializer(serializers.Serializer):
    dentition = serializers.ChoiceField(choices=Dentition.choices)
    tooth = serializers.CharField(max_length=2)
    condition = serializers.ChoiceField(
        choices=ToothCondition.choices, required=False, allow_blank=True
    )


def type_out(t: ProcedureType) -> dict:
    return {
        "id": t.pk,
        "code": t.code,
        "name_ar": t.name_ar,
        "color": t.color,
        "sort": t.sort,
        # The chart row says "بحاجة لأشعة" for a type that needs one first (Youssef, 7 Dec).
        "xray_note": t.xray_note,
    }


def entry_out(e: ToothEntry, user=None, colours: dict | None = None) -> dict:
    """One row of the chart.

    `colours` is the whole patient's claim colours, read in bulk by `claim_colours`: the list asks
    the database a fixed number of times whatever the number of procedures, instead of eleven
    times a row (reviewer, 7 Dec).
    """
    if colours is None or e.pk not in colours:
        claim_status, band = claim_status_of(e), claim_band(e)
        raw_money = entry_money(e)
    else:
        claim_status, band, raw_money = colours[e.pk]
    # The row's money, read from the same figures the colour is read from, so the numbers and the
    # pill can never disagree in front of a patient (Youssef, 8 Dec). A procedure nobody has priced
    # answers None rather than 0.00: zero would read as the clinic charging nothing.
    money = (
        None
        if raw_money is None or raw_money[0] <= 0
        else {
            "total": fmt_egp(raw_money[0]),
            # None when there is no company share at all, which a cash patient has: the column
            # prints a dash rather than a company that paid nothing.
            "company": None if raw_money[1] is None else fmt_egp(raw_money[1]),
            "patient": fmt_egp(raw_money[2]),
        }
    )
    undo = undo_out(e.latest_undo) if e.latest_undo else None
    if undo is not None and user is not None and undo["status"] == "requested":
        # The waiting line names its decider and says "your reply" when it is the viewer's
        # (spec 04): a request that reads as somebody else's job sits unanswered.
        undo["can_decide"] = chart_services._decider_error(user, e.latest_undo) is None
    return {
        "id": e.pk,
        "dentition": e.dentition,
        "tooth": e.tooth,
        "procedure_type": type_out(e.procedure_type),
        "surface": e.surface,
        "status": e.status,
        "doctor": {"id": e.doctor_id, "name": e.doctor.full_name} if e.doctor_id else None,
        "note": e.note,
        # The visit this entry was charted in, when it came from the calendar (spec 04).
        "appointment": e.appointment_id,
        # The claim colour next to the procedure (spec 04): none, requested, partial, approved,
        # rejected. Cash patients have none.
        "claim_status": claim_status,
        # The colour the chart actually paints, read off the money (Youssef, 7 Dec): green only
        # when the company covers the whole price, yellow when the patient carries a share, blue
        # while the request is out, red on a rejection, and the muted dash when nobody asked.
        "claim_band": band,
        # المبلغ، جزء الشركة، جزء المريض (Youssef, 8 Dec).
        "money": money,
        # Does the company have money on this row? Read off the same tuple, so the screen asks for
        # no extra query per row. The row's two exits run the undo path when this is true, and the
        # undo path wants a reason, so the screen asks for one before it sends (Youssef, 8 Dec).
        "company_money": bool(raw_money is not None and raw_money[1]),
        # The undo, right on the entry (spec 04): the next doctor who opens this tooth sees that
        # a completion was undone and why, without opening the audit.
        "undo": undo,
        "created_at": e.created_at.isoformat(),
    }


def undo_out(u) -> dict:
    out = {
        "id": u.pk,
        "entry": u.entry_id,
        "status": u.status,
        "reason": u.reason,
        "requested_by": {"id": u.requested_by_id, "name": u.requested_by.full_name},
        "requested_at": u.requested_at.isoformat(),
        "decided_by": {"id": u.decided_by_id, "name": u.decided_by.full_name}
        if u.decided_by_id
        else None,
        "decided_at": u.decided_at.isoformat() if u.decided_at else None,
        "decision_note": u.decision_note,
        "direct": u.direct,
        "applied_at": u.applied_at.isoformat() if u.applied_at else None,
        "patient": u.entry.patient_id,
        "patient_name": u.entry.patient.full_name,
        "branch": u.branch_id,
        "branch_name": u.branch.name_ar,
        "tooth": u.entry.tooth,
        "procedure": u.entry.procedure_type.name_ar,
    }
    if u.status == UndoStatus.REQUESTED:
        decider = chart_services.expected_decider(u)
        out["waiting_on"] = (
            {"id": decider.pk, "name": decider.full_name} if decider is not None else None
        )
    return out


class PlanCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


def plan_out(p: TreatmentPlan) -> dict:
    entries = list(p.entries.all())
    return {
        "id": p.pk,
        "title": p.title,
        "status": p.status,
        "note": p.note,
        "doctor": {"id": p.doctor_id, "name": p.doctor.full_name} if p.doctor_id else None,
        "accepted_at": p.accepted_at.isoformat() if p.accepted_at else None,
        "accepted_by": (
            {"id": p.accepted_by_id, "name": p.accepted_by.full_name} if p.accepted_by_id else None
        ),
        "created_at": p.created_at.isoformat(),
        "entries": [entry_out(e) for e in entries],
        "summary": {
            "count": len(entries),
            "teeth": sorted({e.tooth for e in entries}),
            "types": sorted({e.procedure_type.name_ar for e in entries}),
        },
    }


def condition_out(c: ToothConditionRow) -> dict:
    return {"id": c.pk, "dentition": c.dentition, "tooth": c.tooth, "condition": c.condition}


class ProcedureTypeNoteSerializer(StrictSerializer):
    """The one setting this surface edits: does the procedure need an X-ray first."""

    xray_note = serializers.BooleanField()
