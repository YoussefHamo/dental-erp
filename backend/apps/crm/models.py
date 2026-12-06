"""CRM: the contact log and the complaint queue, one per branch (docs/spec/crm.md).

The patient file is centre-wide and stays that way; these records are not. A contact logged in
Miami points at the same patient record Alexandria sees, and Alexandria cannot see the contact.
Every read goes through `core.selectors.for_user` (SECURITY.md s4), and `branch` is required on
both tables so there is no row that belongs to nobody.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import BranchScopedModel


class Channel(models.TextChoices):
    CALL = "call", "مكالمة"
    WHATSAPP = "whatsapp", "واتساب"
    PAGE = "page", "رسالة الصفحة"
    SOCIAL = "social", "سوشيال"


# The call centre answers the phone; moderation answers the written channels. A capability covers
# a set of channels, not a person's title (docs/spec/crm.md, roles).
CALL_CHANNELS = frozenset({Channel.CALL})
WRITTEN_CHANNELS = frozenset({Channel.WHATSAPP, Channel.PAGE, Channel.SOCIAL})


class Direction(models.TextChoices):
    IN = "in", "جاي"
    OUT = "out", "رايح"


class Outcome(models.TextChoices):
    BOOKING = "booking", "حجز"
    COMPLAINT = "complaint", "شكوى"
    INQUIRY = "inquiry", "استفسار"
    FOLLOW_UP = "follow_up", "متابعة"


class ComplaintStatus(models.TextChoices):
    OPEN = "open", "مفتوحة"
    HANDLED = "handled", "اتظبطت"
    CLOSED = "closed", "مقفولة"


class ContactLog(BranchScopedModel):
    """One contact, logged by hand: a call, a WhatsApp, a page message, a social message.

    The patient is required and is never created by guessing: the caller is either found by phone
    or made on the spot from name and phone only (docs/spec/crm.md, contact log).
    """

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    channel = models.CharField(max_length=12, choices=Channel.choices)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    outcome = models.CharField(max_length=12, choices=Outcome.choices)
    note = models.CharField(max_length=1000, blank=True, default="")
    # What the contact produced, when it produced something: the visit booked from it, the
    # complaint it raised. An inquiry produces neither, so both are optional.
    appointment = models.ForeignKey(
        "appointments.Appointment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    complaint = models.ForeignKey(
        "crm.Complaint", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["branch", "-created_at"], name="crm_contact_branch_at")]

    def __str__(self) -> str:
        return f"{self.patient_id}: {self.channel} {self.outcome}"


class Complaint(BranchScopedModel):
    """A complaint the branch has to answer, oldest first, to everyone in the branch.

    No assignment and no timer: whoever picks it up is recorded when they handle it, and the
    queue is the branch's shared box (docs/spec/crm.md).
    """

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    channel = models.CharField(max_length=12, choices=Channel.choices)
    subject = models.CharField(max_length=200)
    status = models.CharField(
        max_length=8, choices=ComplaintStatus.choices, default=ComplaintStatus.OPEN
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    resolution = models.CharField(max_length=1000, blank=True, default="")
    handled_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["branch", "status", "created_at"], name="crm_queue")]

    def __str__(self) -> str:
        return f"{self.patient_id}: {self.subject[:40]} ({self.status})"
