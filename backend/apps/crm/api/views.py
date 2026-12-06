"""The CRM API: today's log and the complaint queue, always inside the caller's branch."""

from __future__ import annotations

from datetime import date

from django.utils import timezone
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.core.api.exception_handler import client_ip
from apps.core.errors import NotFoundInBranch
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.crm.api.serializers import (
    ComplaintCreateSerializer,
    ComplaintHandleSerializer,
    ComplaintQuerySerializer,
    ContactCreateSerializer,
    ContactQuerySerializer,
    complaint_out,
    contact_out,
)
from apps.crm.models import ComplaintStatus
from apps.crm.selectors import (
    branch_for_crm,
    complaints_for_user,
    contacts_for_user,
    open_complaints_for_user,
    today_summary,
)
from apps.crm.services import complaints, contacts


class ContactListView(GenericAPIView):
    """Today's contacts for one branch, newest first. One branch only, always."""

    permission_classes = [RolePermission]
    permission_map = {
        "GET": (P.CRM_CALL_CENTRE, P.CRM_MODERATION, P.CRM_COMPLAINT_MANAGE),
        "POST": (P.CRM_CALL_CENTRE, P.CRM_MODERATION, P.CRM_COMPLAINT_MANAGE),
    }

    def get(self, request):
        query = ContactQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        branch = branch_for_crm(request.user, query.validated_data.get("branch"))
        if branch is None:
            raise NotFoundInBranch("Not found.")
        day: date = query.validated_data.get("date") or timezone.localdate()
        rows = contacts_for_user(request.user).filter(branch=branch, created_at__date=day)
        return Response(
            {
                "date": day.isoformat(),
                "branch": {"id": branch.pk, "code": branch.code},
                "results": [contact_out(row) for row in rows[:300]],
            }
        )

    def post(self, request):
        body = ContactCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        row = contacts.log_contact(
            user=request.user,
            patient_id=data["patient"],
            channel=data["channel"],
            direction=data["direction"],
            outcome=data["outcome"],
            note=data.get("note", ""),
            branch_id=data.get("branch"),
            appointment_id=data.get("appointment"),
            complaint_id=data.get("complaint"),
            ip=client_ip(request),
        )
        row = contacts_for_user(request.user).get(pk=row.pk)
        return Response(contact_out(row), status=201)


class CrmTodayView(GenericAPIView):
    """The day in three counts: contacts per person per channel, CRM bookings, open complaints."""

    permission_classes = [RolePermission]
    permission_map = {"GET": (P.CRM_CALL_CENTRE, P.CRM_MODERATION, P.CRM_COMPLAINT_MANAGE)}

    def get(self, request):
        query = ContactQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        branch = branch_for_crm(request.user, query.validated_data.get("branch"))
        if branch is None:
            raise NotFoundInBranch("Not found.")
        day: date = query.validated_data.get("date") or timezone.localdate()
        return Response(today_summary(request.user, branch, day))


class ComplaintListView(GenericAPIView):
    """The branch's complaints: open ones oldest first, the rest newest first."""

    permission_classes = [RolePermission]
    permission_map = {
        "GET": P.CRM_COMPLAINT_MANAGE,
        "POST": P.CRM_COMPLAINT_MANAGE,
    }

    def get(self, request):
        query = ComplaintQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        branch = branch_for_crm(request.user, query.validated_data.get("branch"))
        if branch is None:
            raise NotFoundInBranch("Not found.")
        status = query.validated_data.get("status")
        if status == ComplaintStatus.OPEN or status is None:
            rows = open_complaints_for_user(request.user).filter(branch=branch)
        else:
            rows = (
                complaints_for_user(request.user)
                .filter(branch=branch, status=status)
                .order_by("-created_at", "-pk")
            )
        return Response(
            {
                "branch": {"id": branch.pk, "code": branch.code},
                "results": [complaint_out(row) for row in rows[:300]],
            }
        )

    def post(self, request):
        body = ComplaintCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        row = complaints.open_complaint(
            user=request.user,
            patient_id=data["patient"],
            channel=data["channel"],
            subject=data["subject"],
            branch_id=data.get("branch"),
            ip=client_ip(request),
        )
        return Response(
            complaint_out(complaints.complaint_for_user(request.user, row.pk)), status=201
        )


class ComplaintHandleView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.CRM_COMPLAINT_MANAGE}

    def post(self, request, pk):
        body = ComplaintHandleSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = complaints.handle_complaint(
            user=request.user,
            complaint_id=pk,
            resolution=body.validated_data["resolution"],
            ip=client_ip(request),
        )
        return Response(complaint_out(row))


class ComplaintCloseView(GenericAPIView):
    permission_classes = [RolePermission]
    permission_map = {"POST": P.CRM_COMPLAINT_MANAGE}

    def post(self, request, pk):
        row = complaints.close_complaint(user=request.user, complaint_id=pk, ip=client_ip(request))
        return Response(complaint_out(row))
