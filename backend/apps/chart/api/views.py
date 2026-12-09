from __future__ import annotations

from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.chart import selectors, services
from apps.chart.api.serializers import (
    EntryCreateSerializer,
    EntryStatusSerializer,
    PlanCreateSerializer,
    ProcedureTypeNoteSerializer,
    ToothConditionSerializer,
    UndoCreateSerializer,
    UndoDecisionSerializer,
    condition_out,
    entry_out,
    plan_out,
    type_out,
    undo_out,
)
from apps.chart.models import (
    Dentition,
    ProcedureStatus,
    ProcedureType,
    Surface,
    ToothCondition,
    ToothEntry,
    TreatmentPlan,
    UndoRequest,
)
from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.params import int_query
from apps.core.permissions import BranchScopedPermission, RolePermission
from apps.core.permissions_registry import P
from apps.core.selectors import for_user
from apps.patients.services.patients import get_patient_for_user


def _entry_for_user(user, pk: int) -> ToothEntry:
    qs = ToothEntry.objects.select_related("procedure_type", "doctor", "branch")
    entry = for_user(qs, user).filter(pk=pk).first()
    if entry is None:
        raise NotFoundInBranch("Not found.")
    return entry


class PatientChartView(GenericAPIView):
    """The whole chart of one patient: entries, tooth states and the type colours to draw."""

    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"GET": P.CHART_READ}
    branch_attr = "branch_id"

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        dentition = request.query_params.get("dentition") or None
        entries = list(selectors.entries_for_patient(request.user, patient.pk, dentition))
        # The claim colours of the whole patient in one pass, so the list does not ask per row.
        from apps.insurance.services.approvals import claim_colours

        colours = claim_colours(entries)
        selectors.attach_latest_undo(entries)
        conditions = selectors.conditions_for_patient(request.user, patient.pk)
        if dentition in Dentition.values:
            conditions = conditions.filter(dentition=dentition)
        return Response(
            {
                "patient": patient.pk,
                "dentition": dentition,
                "entries": [entry_out(e, request.user, colours) for e in entries],
                "tooth_conditions": [condition_out(c) for c in conditions],
                "procedure_types": [type_out(t) for t in selectors.active_procedure_types()],
                "choices": {
                    "dentitions": [
                        {"value": v, "label": str(label)} for v, label in Dentition.choices
                    ],
                    "statuses": [
                        {"value": v, "label": str(label)} for v, label in ProcedureStatus.choices
                    ],
                    "surfaces": [{"value": v, "label": str(label)} for v, label in Surface.choices],
                    "conditions": [
                        {"value": v, "label": str(label)} for v, label in ToothCondition.choices
                    ],
                },
            }
        )


class PriorApprovalView(GenericAPIView):
    """Was there an approval for this procedure on this tooth before? (Youssef, 5 Dec)

    The chart asks before it writes anything: if the company already answered the same procedure
    on the same tooth in an earlier visit, the doctor is told its date and chooses.
    """

    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"GET": P.CHART_READ}

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        tooth = (request.query_params.get("tooth") or "").strip()
        procedure_type = int_query(request, "procedure_type", "bad_procedure_type_id")
        if not tooth or procedure_type is None:
            return Response({"found": False})
        from apps.insurance.services.approvals import prior_approval_for

        prior = prior_approval_for(
            patient_id=patient.pk, tooth=tooth, procedure_type_id=procedure_type
        )
        if prior is None:
            return Response({"found": False})
        return Response(
            {
                "found": True,
                "status": prior.status,
                "decided_on": (prior.decided_at.date().isoformat() if prior.decided_at else None),
                "entry": prior.entry_id,
                "approved_percent_bp": prior.approved_percent_bp,
                "company": prior.company.name if prior.company_id else "",
            }
        )


class ChartEntryCreateView(GenericAPIView):
    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"POST": P.CHART_WRITE}
    serializer_class = EntryCreateSerializer

    def post(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        data = EntryCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        from django.db import transaction

        with transaction.atomic():
            entry = services.record_entry(
                user=request.user,
                patient=patient,
                dentition=v["dentition"],
                tooth=v["tooth"],
                procedure_type_id=v["procedure_type"],
                surface=v.get("surface", Surface.WHOLE),
                status=v.get("status", ProcedureStatus.PLANNED),
                note=v.get("note", ""),
                plan_id=v.get("plan"),
                appointment_id=v.get("appointment"),
                ip=client_ip(request),
            )
            if v.get("ask_approval"):
                # The entry and its request stand or fall together: a procedure waiting on the
                # company must never be left in the chart without the request that explains it.
                from apps.insurance.services.approvals import request_approval

                request_approval(user=request.user, entry=entry, ip=client_ip(request))
        entry = ToothEntry.objects.select_related("procedure_type", "doctor").get(pk=entry.pk)
        return Response(entry_out(entry, request.user), status=201)


class ChartEntryStatusView(GenericAPIView):
    permission_classes = [RolePermission, BranchScopedPermission]
    # Leaving completed, and deleting the entry outright, is the money side of a completion: any one
    # of the two rights will do, and the service says which act needs which (Youssef, 8 Dec).
    permission_map = {
        "PATCH": P.CHART_WRITE,
        "DELETE": (P.CHART_UNCOMPLETE, P.CHART_COMPLETE),
    }
    serializer_class = EntryStatusSerializer

    def patch(self, request, pk):
        entry = _entry_for_user(request.user, pk)
        self.check_object_permissions(request, entry)
        data = EntryStatusSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        entry = services.set_entry_status(
            user=request.user,
            entry=entry,
            status=data.validated_data["status"],
            reason=data.validated_data.get("reason", ""),
            ip=client_ip(request),
        )
        return Response(entry_out(entry, request.user))

    def delete(self, request, pk):
        """Take the procedure off the chart. A soft delete: the audit row keeps what it was."""
        entry = _entry_for_user(request.user, pk)
        self.check_object_permissions(request, entry)
        # The reason is required and the service judges it: a line in the log that cannot say why
        # the row went is the one line nobody can act on later (reviewer, 8 Dec).
        reason = str(request.data.get("reason") or "")
        services.delete_entry(user=request.user, entry=entry, reason=reason, ip=client_ip(request))
        return Response(status=204)


class ToothConditionView(GenericAPIView):
    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"PUT": P.CHART_WRITE}
    serializer_class = ToothConditionSerializer

    def put(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        data = ToothConditionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        row = services.set_tooth_condition(
            user=request.user,
            patient=patient,
            dentition=v["dentition"],
            tooth=v["tooth"],
            condition=v.get("condition", ""),
            ip=client_ip(request),
        )
        return Response({"condition": condition_out(row) if row else None})


class PlanListCreateView(GenericAPIView):
    """Alternative treatment plans for one patient: the doctor writes, reception records consent."""

    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"GET": P.PLANS_READ, "POST": P.PLANS_WRITE}
    serializer_class = PlanCreateSerializer

    def get(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        plans = selectors.plans_for_patient(request.user, patient.pk)
        return Response({"count": len(plans), "results": [plan_out(p) for p in plans]})

    def post(self, request, pk):
        patient = get_patient_for_user(request.user, pk)
        self.check_object_permissions(request, patient)
        data = PlanCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        plan = services.create_plan(
            user=request.user,
            patient=patient,
            title=data.validated_data["title"],
            note=data.validated_data.get("note", ""),
            ip=client_ip(request),
        )
        plan = selectors.plans_for_patient(request.user, patient.pk).get(pk=plan.pk)
        return Response(plan_out(plan), status=201)


class PlanAcceptView(GenericAPIView):
    """Reception marks the patient's consent on one plan."""

    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"POST": P.PLANS_ACCEPT}

    def post(self, request, pk):
        qs = TreatmentPlan.objects.select_related("branch")
        plan = for_user(qs, request.user).filter(pk=pk).first()
        if plan is None:
            raise NotFoundInBranch("Not found.")
        self.check_object_permissions(request, plan)
        plan = services.accept_plan(user=request.user, plan=plan, ip=client_ip(request))
        plan = selectors.plans_for_patient(request.user, plan.patient_id).get(pk=plan.pk)
        return Response(plan_out(plan))


def _undo_for_user(user, pk: int) -> UndoRequest:
    row = (
        for_user(
            UndoRequest.objects.select_related(
                "entry", "entry__procedure_type", "requested_by", "decided_by"
            ),
            user,
        )
        .filter(pk=pk)
        .first()
    )
    if row is None:
        raise NotFoundInBranch("Not found.")
    return row


class EntryUndoView(GenericAPIView):
    """Ask to undo a completed procedure; a chart.undo_direct holder applies it at once."""

    permission_classes = [RolePermission, BranchScopedPermission]
    permission_map = {"POST": P.CHART_UNDO_REQUEST}
    branch_attr = "branch_id"

    def post(self, request, pk):
        entry = _entry_for_user(request.user, pk)
        self.check_object_permissions(request, entry)
        data = UndoCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = services.request_undo(
            user=request.user,
            entry=entry,
            reason=data.validated_data["reason"],
            ip=client_ip(request),
        )
        return Response(undo_out(row), status=201)


class UndoRequestListView(GenericAPIView):
    """The undo queue of the caller's branches: open requests first, each with can_decide."""

    permission_classes = [RolePermission]
    permission_map = {"GET": P.CHART_READ}

    def get(self, request):
        rows = for_user(
            UndoRequest.objects.select_related(
                "entry",
                "entry__procedure_type",
                "entry__patient",
                "branch",
                "requested_by",
                "decided_by",
            ),
            request.user,
        )
        status = request.query_params.get("status")
        if status in ("requested", "approved", "refused", "cancelled"):
            rows = rows.filter(status=status)
        elif not status:
            rows = rows.filter(status="requested")
        if request.query_params.get("mine") == "1":
            rows = rows.filter(requested_by=request.user)
        out = []
        for row in rows[:100]:
            body = undo_out(row)
            body["can_decide"] = services._decider_error(request.user, row) is None
            out.append(body)
        return Response({"results": out})


class UndoDecideView(GenericAPIView):
    """Approve (which applies) or refuse. Who may answer is the service's call."""

    permission_classes = [RolePermission]
    permission_map = {"POST": P.CHART_READ}

    def post(self, request, pk):
        row = _undo_for_user(request.user, pk)
        data = UndoDecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = services.decide_undo(
            user=request.user,
            undo=row,
            approve=data.validated_data["decision"] == "approve",
            note=data.validated_data["note"],
            ip=client_ip(request),
        )
        return Response(undo_out(row))


class UndoCancelView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.CHART_READ}

    def post(self, request, pk):
        row = _undo_for_user(request.user, pk)
        row = services.cancel_undo(user=request.user, undo=row, ip=client_ip(request))
        return Response(undo_out(row))


class ProcedureTypeListView(GenericAPIView):
    """The chart's procedure types, for the settings screen that edits them.

    Reading them needs only the price book's read right: the settings screen shows them beside the
    prices, and every role that may quote a price may see what the types are.
    """

    permission_classes = [RolePermission]
    permission_map = {"GET": P.PRICING_READ}

    def get(self, request):
        rows = ProcedureType.objects.filter(is_deleted=False).order_by("sort", "code")
        return Response({"types": [type_out(row) for row in rows]})


class ProcedureTypeUpdateView(GenericAPIView):
    """Edit a procedure type's own settings. Today that is the X-ray note (Youssef, 7 Dec).

    A warning only: nothing refuses a booking or a completion because of it, so this screen can
    never take work away from the clinic.
    """

    permission_classes = [RolePermission]
    permission_map = {"PATCH": P.PRICING_MANAGE}
    serializer_class = ProcedureTypeNoteSerializer

    def patch(self, request, pk):
        d = ProcedureTypeNoteSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        row = services.set_type_note(
            user=request.user,
            type_id=pk,
            xray_note=d.validated_data["xray_note"],
            ip=client_ip(request),
        )
        return Response(type_out(row))
