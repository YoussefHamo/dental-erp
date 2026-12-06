"""CRM reads. Branch scoping lives in core.selectors and is applied here, nowhere else."""

from __future__ import annotations

from django.db.models import QuerySet

from apps.core.models import Branch, User
from apps.core.selectors import allowed_branch_ids, for_user
from apps.crm.models import Complaint, ComplaintStatus, ContactLog


def branch_for_crm(user: User, branch_id: int | None) -> Branch | None:
    """The branch a CRM record belongs to: the one asked for, if the caller works there.

    A branch the caller does not work in is not found, the same answer an invoice from another
    branch gets. With no branch asked for, a caller who works in exactly one gets that one.
    """
    allowed = allowed_branch_ids(user)
    if branch_id is None:
        if len(allowed) != 1:
            return None
        branch_id = next(iter(allowed))
    if branch_id not in allowed:
        return None
    return Branch.objects.filter(pk=branch_id).first()


def contacts_for_user(user: User) -> QuerySet[ContactLog]:
    return for_user(
        ContactLog.objects.select_related("patient", "branch", "created_by", "appointment"),
        user,
    )


def complaints_for_user(user: User) -> QuerySet[Complaint]:
    return for_user(
        Complaint.objects.select_related("patient", "branch", "opened_by", "handled_by"), user
    )


def open_complaints_for_user(user: User) -> QuerySet[Complaint]:
    """The queue: open complaints, oldest first, to everyone in the branch."""
    return complaints_for_user(user).filter(status=ComplaintStatus.OPEN)
