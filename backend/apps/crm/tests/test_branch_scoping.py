"""The CRM is per branch; the patient file is not (docs/spec/crm.md).

The test this module exists for: one patient, a contact logged in each of two branches, and each
branch sees only its own row while both point at the same patient record.
"""

import pytest

from apps.core.errors import NotFoundInBranch, PermissionDeniedForRole
from apps.core.models import Branch, User, UserPermission
from apps.core.permissions_registry import P
from apps.crm.models import ContactLog
from apps.crm.selectors import complaints_for_user, contacts_for_user, open_complaints_for_user
from apps.crm.services.complaints import handle_complaint, open_complaint
from apps.crm.services.contacts import log_contact
from apps.patients.tests.helpers import client_for, payload


def _grant(user, *codes):
    for code in codes:
        UserPermission.objects.create(user=user, codename=code, effect="grant")
    return User.objects.get(pk=user.pk)  # the permission set is cached on the instance


@pytest.fixture
def world(make_user):
    mi = _grant(make_user("reception", ["MI"]), P.CRM_CALL_CENTRE)
    sm = _grant(make_user("reception", ["SM"]), P.CRM_CALL_CENTRE)
    # The file is centre-wide: the patient is registered in Miami and both branches log against it.
    patient = client_for(make_user).post("/api/v1/patients/", payload(), format="json").json()["id"]
    return {
        "mi": mi,
        "sm": sm,
        "patient": patient,
        "MI": Branch.objects.get(code="MI").pk,
        "SM": Branch.objects.get(code="SM").pk,
    }


def ask(world, user, branch_key, note, **over):
    body = {
        "user": user,
        "patient_id": world["patient"],
        "channel": "call",
        "direction": "in",
        "outcome": "inquiry",
        "note": note,
        "branch_id": world[branch_key],
    }
    body.update(over)
    return log_contact(**body)


def test_a_contact_in_miami_is_invisible_in_alexandria(world):
    mi_row = ask(world, world["mi"], "MI", "سأل عن التكلفة")
    sm_row = ask(world, world["sm"], "SM", "سأل عن المواعيد")

    # The same patient record behind both contacts.
    assert mi_row.patient_id == sm_row.patient_id == world["patient"]

    # And each branch sees only its own row.
    assert list(contacts_for_user(world["mi"])) == [mi_row]
    assert list(contacts_for_user(world["sm"])) == [sm_row]
    assert ContactLog.objects.count() == 2


def test_a_branch_cannot_log_a_contact_into_another_branch(world):
    with pytest.raises(NotFoundInBranch):
        ask(world, world["mi"], "SM", "من مكتب تاني")
    assert ContactLog.objects.count() == 0


def test_the_channel_decides_which_capability_is_needed(world, make_user):
    # The call centre logs calls; it does not answer WhatsApp.
    with pytest.raises(PermissionDeniedForRole):
        ask(world, world["mi"], "MI", "واتساب", channel="whatsapp")

    # A moderation person is given the written channels only, so a call is not theirs.
    moderation = _grant(make_user("reception", ["SM"]), P.CRM_MODERATION)
    ask(world, moderation, "SM", "واتساب", channel="whatsapp")
    with pytest.raises(PermissionDeniedForRole):
        ask(world, moderation, "SM", "مكالمة")


def test_a_complaint_belongs_to_its_branch_and_nothing_else(world):
    complained = _grant(world["mi"], P.CRM_COMPLAINT_MANAGE)
    row = open_complaint(
        user=complained,
        patient_id=world["patient"],
        channel="call",
        subject="استنى كتير",
        branch_id=world["MI"],
    )
    assert list(open_complaints_for_user(complained)) == [row]
    # Alexandria's queue is empty: the same patient is there, the complaint is not.
    assert list(complaints_for_user(world["sm"])) == []

    handled = handle_complaint(user=complained, complaint_id=row.pk, resolution="اتصلنا بيها")
    assert handled.status == "handled" and handled.handled_by_id == complained.pk
    assert list(open_complaints_for_user(complained)) == []


def test_a_complaint_is_not_gated_on_the_channel(world, make_user):
    """The call centre raises a complaint from a phone call, moderation from a WhatsApp (Main)."""
    callcentre = _grant(make_user("reception", ["MI"]), P.CRM_CALL_CENTRE, P.CRM_COMPLAINT_MANAGE)
    raised = open_complaint(
        user=callcentre,
        patient_id=world["patient"],
        channel="call",
        subject="الشكوى في المكالمة",
        branch_id=world["MI"],
    )
    assert raised.channel == "call"
    # The same person raises one on a written channel: the right is the complaint, not the channel.
    other = open_complaint(
        user=callcentre,
        patient_id=world["patient"],
        channel="whatsapp",
        subject="شكوى على الواتساب",
        branch_id=world["MI"],
    )
    assert other.channel == "whatsapp"
