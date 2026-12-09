"""The approval request cycle (spec 04, slice 5, MONEY-RULES 34-35).

Reception asks the company at planning, the company reviewer answers, the entry carries the
colour, and a rejection leaves the patient the whole price when the procedure is completed.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from apps.billing.models import Procedure, ProcedurePrice
from apps.billing.tests.conftest import world as billing_world  # noqa: F401  (reused fixtures)
from apps.chart.models import ProcedureType
from apps.chart.services import record_entry, set_entry_status
from apps.core.errors import InvariantViolation
from apps.core.tests.helpers import logged_in_client
from apps.insurance.models import ApprovalRequest, ApprovalStatus, Company, CompanyKind
from apps.insurance.services.approvals import claim_band
from apps.patients.models import Patient
from apps.patients.tests.helpers import payload

pytestmark = pytest.mark.django_db

_phones = iter(f"0122 900 {n:04d}" for n in range(1000, 9999))


@pytest.fixture
def world(billing_world):  # noqa: F811
    billing_world["c"]["auditor"] = logged_in_client(billing_world["users"]["owner"])
    return billing_world


@pytest.fixture
def reviewer(make_user):
    return logged_in_client(make_user("insurance_auditor", ["MI"]))


@pytest.fixture
def priced_type(world):
    procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
    ProcedurePrice.objects.create(
        procedure=procedure,
        branch=world["branch"],
        grade=world["doctor"].billing.grade,
        amount_pt=300_000,
        effective_from=date(2026, 6, 1),
    )
    kind, _ = ProcedureType.objects.get_or_create(
        code="composite1",
        defaults={"name_ar": "كمبوزيت كلاس 1", "color": "#2563EB", "sort": 0},
    )
    ProcedureType.objects.filter(pk=kind.pk).update(billing_procedure=procedure)
    kind.refresh_from_db()
    return kind


def company_patient(world, coverage="100.00", kind=CompanyKind.PRICE_LIST, percent=None):
    company = Company.objects.create(
        name=f"شركة {kind} {coverage}", kind=kind, share_percent_bp=percent
    )
    if kind == CompanyKind.PRICE_LIST:
        procedure = Procedure.objects.get(pk=world["procs"]["FILL"])
        ProcedurePrice.objects.create(
            procedure=procedure,
            branch=world["branch"],
            grade=world["doctor"].billing.grade,
            company=company,
            amount_pt=250_000,
            effective_from=date(2026, 1, 1),
        )
    body = payload(
        full_name="سلمى محمود فؤاد",
        phone_raw=next(_phones),
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0700",
        coverage_percent=coverage,
    )
    r = world["c"]["reception"].post("/api/v1/patients/", body, format="json")
    assert r.status_code == 201, r.json()
    return company, r.json()["id"]


def planned(world, priced_type, patient_id):
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=patient_id),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    return entry


def ask(world, entry):
    return world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/")


def decide(reviewer, request_id, **body):
    return reviewer.post(f"/api/v1/approvals/{request_id}/decide/", body, format="json")


def test_reception_asks_the_company_at_planning(world, priced_type):
    company, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    r = ask(world, entry)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["status"] == ApprovalStatus.REQUESTED
    assert body["company"]["id"] == company.pk
    assert body["requested_amount"] == "2500.00"  # the company's listed price at 100%
    chart = world["c"]["reception"].get(f"/api/v1/patients/{patient_id}/chart/").json()
    row = next(e for e in chart["entries"] if e["id"] == entry.pk)
    assert row["claim_status"] == ApprovalStatus.REQUESTED  # blue


def test_the_same_procedure_is_never_asked_twice(world, priced_type):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    assert ask(world, entry).status_code == 201
    again = ask(world, entry)
    assert again.status_code == 409, again.json()
    assert again.json()["error"]["code"] == "approval_open"


def test_a_cash_patient_has_nothing_to_approve(world, priced_type):
    entry = record_entry(
        user=world["doctor"],
        patient=Patient.objects.get(pk=world["patient"]),
        dentition="permanent",
        tooth="16",
        procedure_type_id=priced_type.pk,
        status="planned",
    )
    r = ask(world, entry)
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "not_a_company_patient"


def test_the_reviewer_approves_and_the_colour_turns_green(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, status="approved", reason="موافقة كاملة")
    assert r.status_code == 200, r.json()
    assert r.json()["status"] == ApprovalStatus.APPROVED
    assert r.json()["decided_by"] is not None
    row = next(
        e
        for e in world["c"]["reception"]
        .get(f"/api/v1/patients/{patient_id}/chart/")
        .json()["entries"]
        if e["id"] == entry.pk
    )
    assert row["claim_status"] == ApprovalStatus.APPROVED


def test_only_the_reviewer_answers(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    refused = decide(world["c"]["reception"], request_id, status="approved")
    assert refused.status_code == 403, refused.json()


def test_a_rejected_procedure_is_carried_by_the_patient(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    assert decide(reviewer, request_id, status="rejected", reason="غير مغطى").status_code == 200
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.gross_pt == 250_000  # still the company's listed price
    assert entry.company_share_pt == 0
    assert entry.patient_share_pt == 250_000  # the share moved to the patient
    assert entry.coverage_percent_bp == 0


def test_a_partial_approval_prices_at_the_approved_percent(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, status="partial", approved_percent="60.00", reason="جزئي")
    assert r.status_code == 200, r.json()
    assert r.json()["approved_percent"] == "60.00"
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.company_share_pt == 150_000
    assert entry.patient_share_pt == 100_000
    assert entry.coverage_percent_bp == 6_000


def test_a_partial_decision_needs_its_percent(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, status="partial")
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "approval_percent_required"


def test_a_partial_decision_is_a_percent_from_1_to_99(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    for bad in ("0", "100", "120", "0.50"):
        refused = decide(reviewer, request_id, status="partial", approved_percent=bad)
        assert refused.status_code == 400, (bad, refused.json())
        assert refused.json()["error"]["code"] == "bad_approval_percent"

    top = decide(reviewer, request_id, status="partial", approved_percent="99")
    assert top.status_code == 200, top.json()
    assert top.json()["approved_percent"] == "99.00"

    # The lowest partial is one percent, on its own request.
    other = planned(world, priced_type, patient_id)
    other_id = ask(world, other).json()["id"]
    lowest = decide(reviewer, other_id, status="partial", approved_percent="1.00")
    assert lowest.status_code == 200, lowest.json()
    assert lowest.json()["approved_percent"] == "1.00"


def test_a_completed_procedure_takes_the_late_decision(world, priced_type, reviewer):
    """A second ask answered after the freeze moves the money beside it (MONEY-RULES 35)."""
    from apps.insurance.models import EntryAdjustment

    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    first = ask(world, entry).json()["id"]
    decide(reviewer, first, status="approved")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.company_share_pt == 250_000
    again = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "مراجعة تانية"},
        format="json",
    )
    r = decide(reviewer, again.json()["id"], status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()
    entry.refresh_from_db()
    assert entry.company_share_pt == 250_000  # the freeze is untouched
    assert EntryAdjustment.objects.filter(entry=entry).count() == 1


def test_every_approval_endpoint_is_branch_scoped(world, priced_type, reviewer, make_user):
    """Each role works in its own branches only, the insurance auditor included (rule 35)."""
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    other_reception = logged_in_client(make_user("reception", ["SM"]))
    other_auditor = logged_in_client(make_user("insurance_auditor", ["SM"]))
    assert other_reception.post(f"/api/v1/chart/entries/{entry.pk}/approval/").status_code == 404
    request_id = ask(world, entry).json()["id"]
    assert other_auditor.get("/api/v1/approvals/").json() == []
    assert len(world["c"]["reception"].get("/api/v1/approvals/").json()) == 1
    assert decide(other_auditor, request_id, status="approved").status_code == 404
    assert other_reception.post(f"/api/v1/approvals/{request_id}/cancel/").status_code == 404


def test_a_pending_request_holds_the_completion(world, priced_type):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    with pytest.raises(InvariantViolation) as err:
        set_entry_status(user=world["doctor"], entry=entry, status="completed")
    assert err.value.code == "approval_pending"
    canceled = world["c"]["reception"].post(f"/api/v1/approvals/{request_id}/cancel/")
    assert canceled.status_code == 200, canceled.json()
    assert canceled.json()["status"] == ApprovalStatus.CANCELED
    entry.refresh_from_db()
    assert (
        set_entry_status(user=world["doctor"], entry=entry, status="completed").status
        == "completed"
    )


def test_an_answered_request_cannot_be_cancelled(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    decide(reviewer, request_id, status="approved")
    r = world["c"]["reception"].post(f"/api/v1/approvals/{request_id}/cancel/")
    assert r.status_code == 409, r.json()
    assert r.json()["error"]["code"] == "approval_answered"


def test_asking_again_after_a_rejection_needs_a_reason(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    first = ask(world, entry).json()["id"]
    decide(reviewer, first, status="rejected", reason="غير مغطى")
    blank = world["c"]["reception"].post(f"/api/v1/chart/entries/{entry.pk}/approval/")
    assert blank.status_code == 400, blank.json()
    assert blank.json()["error"]["code"] == "reask_reason_required"
    again = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "خطاب جديد من الشركة"},
        format="json",
    )
    assert again.status_code == 201, again.json()
    assert again.json()["reask_reason"] == "خطاب جديد من الشركة"
    assert again.json()["previous_rejection"]["reason"] == "غير مغطى"


def test_a_percent_company_patient_carries_no_card_coverage(world, priced_type):
    """A percent company takes its share of the center price; the card has no percent of its own."""
    company, patient_id = company_patient(
        world, coverage="100.00", kind=CompanyKind.PERCENT, percent=2000
    )
    r = world["c"]["reception"].patch(
        f"/api/v1/patients/{patient_id}/",
        {"coverage_percent": "80.00", "payer_change_reason": "خطاب الشركة"},
        format="json",
    )
    assert r.status_code == 400, r.json()
    assert "coverage_percent" in r.json()["error"]["field_errors"]
    entry = planned(world, priced_type, patient_id)
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.coverage_percent_bp == 2000  # the company's own percent, not the card's
    assert entry.company_share_percent_bp == 2000


def test_cancelling_a_re_ask_keeps_the_earlier_rejection(world, priced_type, reviewer):
    """A cancelled second ask erases nothing: the procedure is still carried by the patient."""
    from apps.insurance.services.approvals import claim_status_of

    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    first = ask(world, entry).json()["id"]
    decide(reviewer, first, status="rejected", reason="غير مغطى")
    again = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "خطاب جديد من الشركة"},
        format="json",
    )
    second = again.json()["id"]
    assert world["c"]["reception"].post(f"/api/v1/approvals/{second}/cancel/").status_code == 200
    assert claim_status_of(entry) == ApprovalStatus.REJECTED
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.coverage_percent_bp == 0
    assert entry.company_share_pt == 0
    assert entry.patient_share_pt == 250_000


def test_cancelling_a_re_ask_keeps_the_earlier_partial_decision(world, priced_type, reviewer):
    from apps.insurance.services.approvals import claim_status_of

    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    first = ask(world, entry).json()["id"]
    decide(reviewer, first, status="partial", approved_percent="60.00", reason="جزئي")
    again = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "مراجعة تانية"},
        format="json",
    )
    second = again.json()["id"]
    assert world["c"]["reception"].post(f"/api/v1/approvals/{second}/cancel/").status_code == 200
    assert claim_status_of(entry) == ApprovalStatus.PARTIAL
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.coverage_percent_bp == 6_000
    assert entry.company_share_pt == 150_000
    assert entry.patient_share_pt == 100_000


def test_a_rejection_needs_the_reason_the_company_gave(world, priced_type, reviewer):
    """Spec 04 records the reason with the rejection, so a bare rejection is refused."""
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    r = decide(reviewer, request_id, status=ApprovalStatus.REJECTED)
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "reject_reason_required"
    assert r.json()["error"]["field_errors"]["reason"] == ["Required."]

    # the request is still waiting, so the reason can be given in a second call
    r = decide(reviewer, request_id, status=ApprovalStatus.REJECTED, reason="مش مغطاة في العقد")
    assert r.status_code == 200, r.json()
    assert r.json()["status"] == ApprovalStatus.REJECTED
    assert r.json()["reason"] == "مش مغطاة في العقد"


# --- the split is the decision (Youssef, 5 Dec) ----------------------------------------------


def test_the_reviewer_sets_the_split_and_the_answer_follows_it(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    r = decide(reviewer, request_id, company_percent="60")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["status"] == "partial"
    assert body["approved_percent"] == "60.00"
    # The amount follows the frozen gross, so it lands with the completion, not the answer.
    assert body["approved_amount"] is None

    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.company_share_pt == 150_000
    assert entry.patient_share_pt == 100_000


def test_a_full_share_is_an_approval_and_a_zero_share_is_a_rejection(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)

    full_id = ask(world, entry).json()["id"]
    full = decide(reviewer, full_id, company_percent="100")
    assert full.status_code == 200, full.json()
    assert full.json()["status"] == "approved"

    other = planned(world, priced_type, patient_id)
    zero_id = ask(world, other).json()["id"]
    refused = decide(reviewer, zero_id, company_percent="0")
    assert refused.status_code == 400, refused.json()
    assert refused.json()["error"]["code"] == "reject_reason_required"

    none = decide(reviewer, zero_id, company_percent="0", reason="الشركة رفضت")
    assert none.status_code == 200, none.json()
    assert none.json()["status"] == "rejected"
    assert none.json()["approved_amount"] == "0.00"


def test_the_split_is_a_percent_from_0_to_100(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    for bad in ("120", "-1"):
        refused = decide(reviewer, request_id, company_percent=bad)
        assert refused.status_code == 400, (bad, refused.json())
        assert refused.json()["error"]["code"] == "bad_approval_percent"


def test_the_reviewers_percent_is_the_share_even_when_the_card_says_less(
    world, priced_type, reviewer
):
    """Youssef, 5 Dec: "يغطي زي ما المراجع بيقول، الكلمه الاخيره ترجع للمراجع".

    A 50% card and a reviewer who says 100 means the company carries the whole gross. The card is
    what applies when nobody answered, not a ceiling over the answer.
    """
    _, patient_id = company_patient(world, coverage="50.00")
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    r = decide(reviewer, request_id, company_percent="100")
    assert r.status_code == 200, r.json()
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.coverage_percent_bp == 10_000
    assert entry.company_share_pt == entry.gross_pt
    assert entry.patient_share_pt == 0


def test_an_answer_and_a_split_that_disagree_are_refused(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]

    r = decide(reviewer, request_id, status="rejected", company_percent="100")
    assert r.status_code == 400, r.json()
    assert r.json()["error"]["code"] == "approval_status_contradicts_split"

    # Saying the same thing twice is not a contradiction.
    same = decide(reviewer, request_id, status="partial", company_percent="60")
    assert same.status_code == 200, same.json()
    assert same.json()["approved_percent"] == "60.00"


def test_the_reviewer_is_told_of_a_new_request_with_who_patient_and_procedure(
    world, priced_type, make_user
):
    from apps.core.models import Notification

    auditor = make_user("insurance_auditor", ["MI"])
    other_branch_auditor = make_user("insurance_auditor", ["SM"])
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    assert ask(world, entry).status_code == 201
    row = Notification.objects.get(user=auditor, kind="approval_requested")
    requester = world["users"]["reception"]
    assert requester.full_name in row.body_ar
    assert entry.patient.full_name in row.body_ar
    assert entry.procedure_type.name_ar in row.body_ar
    assert row.object_type == "approval"
    assert row.object_id.isdigit()
    # Only the branch reviewer hears it: not the requester, another branch, or the owner.
    assert not Notification.objects.filter(
        kind="approval_requested", user__in=[requester, other_branch_auditor]
    ).exists()
    assert not Notification.objects.filter(
        kind="approval_requested", user=world["users"]["owner"]
    ).exists()


def test_the_requester_who_is_themselves_a_reviewer_is_not_told_of_their_own_ask(
    world, priced_type, make_user
):
    """The exclusion has teeth: an auditor asking is still not told of their own request."""
    from apps.core.models import Notification

    auditor = make_user("insurance_auditor", ["MI"])
    colleague = make_user("insurance_auditor", ["MI"])
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    from apps.insurance.services.approvals import request_approval

    request_approval(user=auditor, entry=entry)
    assert Notification.objects.filter(kind="approval_requested", user=auditor).count() == 0
    assert Notification.objects.filter(kind="approval_requested", user=colleague).count() == 1


def test_a_branch_with_no_reviewer_tells_the_owner(world, priced_type):
    """A branch with no active auditor: the ask must not vanish, the owner hears it instead."""
    from apps.core.models import Notification

    # The billing world's own auditor is the only reviewer in MI; with nobody on duty there is
    # no one to tell, which used to be a silent hole (reviewer, 6 Dec: AG raised the count by 0).
    world["users"]["auditor"].is_active = False
    world["users"]["auditor"].save(update_fields=["is_active"])
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    assert ask(world, entry).status_code == 201
    assert (
        Notification.objects.filter(kind="approval_requested", user=world["users"]["owner"]).count()
        == 1
    )
    assert not Notification.objects.filter(
        kind="approval_requested", user=world["users"]["auditor"]
    ).exists()


# ---- the reviewer types the amounts (Youssef, 7 Dec) -------------------------------------------


def chart_row(world, patient_id, entry_pk):
    rows = world["c"]["reception"].get(f"/api/v1/patients/{patient_id}/chart/").json()["entries"]
    return next(e for e in rows if e["id"] == entry_pk)


def test_the_insurance_amount_is_the_answer_and_the_patient_carries_the_rest(
    world, priced_type, reviewer
):
    # 2,500 is the company's listed price; 1,500 of it leaves 1,000 with the patient.
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, insurance_amount="1500.00")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["status"] == ApprovalStatus.PARTIAL
    assert Decimal(body["approved_amount"]) == Decimal("1500.00")
    assert Decimal(body["patient_amount"]) == Decimal("1000.00")
    assert Decimal(body["total_amount"]) == Decimal("2500.00")
    assert body["total_overridden"] is False
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.gross_pt == 250_000
    assert entry.company_share_pt == 150_000
    assert entry.patient_share_pt == 100_000


def test_an_amount_that_covers_the_whole_price_is_an_approval_and_paints_green(
    world, priced_type, reviewer
):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, insurance_amount="2500.00")
    assert r.status_code == 200, r.json()
    assert r.json()["status"] == ApprovalStatus.APPROVED
    assert Decimal(r.json()["patient_amount"]) == Decimal("0.00")
    entry.refresh_from_db()
    assert claim_band(entry) == "full"
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.patient_share_pt == 0


def test_a_total_typed_for_one_procedure_never_touches_the_price_list(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, total_amount="2000.00", insurance_amount="2000.00")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert Decimal(body["total_amount"]) == Decimal("2000.00")
    assert body["total_overridden"] is True
    assert Decimal(body["patient_amount"]) == Decimal("0.00")
    # the approvals row says the total is not the book price (the screen shows the marker)
    listed = reviewer.get("/api/v1/approvals/?status=approved").json()
    assert next(a for a in listed if a["id"] == request_id)["total_overridden"] is True
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.gross_pt == 200_000
    assert entry.company_share_pt == 200_000
    assert entry.patient_share_pt == 0
    # and the list every other patient is priced from still says 2,500
    assert ProcedurePrice.objects.get(company__isnull=False).amount_pt == 250_000


def test_an_amount_over_the_total_leaves_the_patient_nothing(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, total_amount="2000.00", insurance_amount="3000.00")
    assert r.status_code == 200, r.json()
    assert Decimal(r.json()["patient_amount"]) == Decimal("0.00")
    set_entry_status(user=world["doctor"], entry=entry, status="completed")
    entry.refresh_from_db()
    assert entry.gross_pt == 200_000
    assert entry.patient_share_pt == 0


def test_a_zero_amount_is_a_rejection_and_still_needs_the_reason(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    refused = decide(reviewer, request_id, insurance_amount="0.00")
    assert refused.status_code == 400, refused.json()
    ok = decide(reviewer, request_id, insurance_amount="0.00", reason="غير مغطى في العقد")
    assert ok.status_code == 200, ok.json()
    assert ok.json()["status"] == ApprovalStatus.REJECTED
    entry.refresh_from_db()
    assert claim_band(entry) == "rejected"


def test_a_negative_amount_never_reaches_the_request(world, priced_type, reviewer):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    r = decide(reviewer, request_id, insurance_amount="-1.00")
    assert r.status_code == 400, r.json()
    assert ApprovalRequest.objects.get(pk=request_id).status == ApprovalStatus.REQUESTED


def test_the_colour_is_read_off_the_money_not_the_status(world, priced_type, reviewer):
    # A ninety percent approval is an approval and still leaves the patient a tenth, so the chart
    # must not paint it green.
    _, patient_id = company_patient(world, coverage="90.00")
    entry = planned(world, priced_type, patient_id)
    assert claim_band(entry) == "none"
    request_id = ask(world, entry).json()["id"]
    entry.refresh_from_db()
    assert claim_band(entry) == "waiting"
    decide(reviewer, request_id, insurance_amount="2250.00")
    entry.refresh_from_db()
    assert claim_band(entry) == "share"


# ---- the reviewer's home block (Youssef, 7 Dec) -------------------------------------------------


def test_the_reviewers_home_lists_his_waiting_requests_until_he_answers(
    world, priced_type, reviewer
):
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    request_id = ask(world, entry).json()["id"]
    block = reviewer.get("/api/v1/home/").json()["approvals_waiting"]
    assert block["count"] == 1
    assert block["rows"][0]["id"] == request_id
    assert block["rows"][0]["patient_name"] == "سلمى محمود فؤاد"
    # he still sees it on the next visit to the screen: nothing but an answer removes it
    assert reviewer.get("/api/v1/home/").json()["approvals_waiting"]["count"] == 1
    assert decide(reviewer, request_id, insurance_amount="2500.00").status_code == 200
    assert reviewer.get("/api/v1/home/").json()["approvals_waiting"]["count"] == 0


def test_someone_who_cannot_decide_gets_no_block(world, priced_type):
    _, patient_id = company_patient(world)
    ask(world, planned(world, priced_type, patient_id))
    assert world["c"]["reception"].get("/api/v1/home/").json()["approvals_waiting"] is None


def test_the_block_stays_inside_the_reviewers_branches(world, priced_type, make_user):
    _, patient_id = company_patient(world)
    ask(world, planned(world, priced_type, patient_id))
    elsewhere = logged_in_client(make_user("insurance_auditor", ["SM"]))
    assert elsewhere.get("/api/v1/home/").json()["approvals_waiting"]["count"] == 0


def test_an_older_request_answered_by_percent_still_shows_its_share(world, priced_type, reviewer):
    """The list row reads that request's own answer, a percent answer included (reviewer, 8 Dec).

    The first ask was answered 60%, the second was rejected, and the first row read 0.00 approved
    with the whole price on the patient: the row read `approved_amount`, which a percent answer
    leaves null. The percent is that request's own share of the same total.
    """
    _, patient_id = company_patient(world)
    entry = planned(world, priced_type, patient_id)
    first = ask(world, entry).json()["id"]
    r = decide(reviewer, first, company_percent="60")
    assert r.status_code == 200, r.json()
    again = world["c"]["reception"].post(
        f"/api/v1/chart/entries/{entry.pk}/approval/",
        {"reason": "مراجعة تانية"},
        format="json",
    )
    r = decide(reviewer, again.json()["id"], status="rejected", reason="غير مغطى")
    assert r.status_code == 200, r.json()

    rows = reviewer.get(f"/api/v1/approvals/?patient={patient_id}").json()
    row = next(x for x in rows if x["id"] == first)
    assert row["approved_amount"] is None  # a percent answer, as the record has it
    assert Decimal(row["total_amount"]) == Decimal("2500.00")
    assert Decimal(row["company_amount"]) == Decimal("1500.00")
    assert Decimal(row["patient_amount"]) == Decimal("1000.00")


def test_the_approval_list_refuses_a_patient_filter_that_is_not_a_number(
    world, priced_type, reviewer
):
    """Audit, 9 Dec: `?patient=abc` answered 500; it answers 400, and a number still lists."""
    _, patient_id = company_patient(world)
    ask(world, planned(world, priced_type, patient_id))

    junk = reviewer.get("/api/v1/approvals/?patient=abc")
    assert junk.status_code == 400, junk.content
    assert junk.json()["error"]["code"] == "bad_patient_id"

    rows = reviewer.get(f"/api/v1/approvals/?patient={patient_id}")
    assert rows.status_code == 200, rows.content
    assert len(rows.json()) == 1
