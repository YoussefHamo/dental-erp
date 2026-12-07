from datetime import date

import pytest
from django.db import IntegrityError, connection, transaction

from apps.core.models import AuditLog, Branch
from apps.patients.models import Patient, PatientFileCounter
from apps.patients.services.patients import next_file_number
from apps.patients.tests.helpers import client_for, national_id, payload

URL = "/api/v1/patients/"


def create(client, **over):
    return client.post(URL, payload(**over), format="json")


# --- create, file number ----------------------------------------------------------------------
def test_create_assigns_a_branch_prefixed_file_number_and_canonical_phone(make_user):
    client = client_for(make_user)
    response = create(client)
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["file_number"] == "MI-000001"
    assert body["branch"]["code"] == "MI"
    assert body["phone"] == "+201002748815" and body["phone_raw"] == "0100 274 8815"
    assert body["age"] is not None
    second = create(client, full_name="كريم سيد عبد الحميد", phone_raw="01112223334").json()
    assert second["file_number"] == "MI-000002"


def test_numbers_are_per_branch_and_never_reused_after_a_delete(make_user):
    owner = client_for(make_user, "owner", ())
    sm = Branch.objects.get(code="SM").pk
    mi = Branch.objects.get(code="MI").pk
    a = create(owner, branch=mi).json()
    b = create(owner, branch=sm, full_name="سارة محمد علي", phone_raw="01112223334").json()
    assert (a["file_number"], b["file_number"]) == ("MI-000001", "SM-000001")
    assert (
        owner.delete(f"{URL}{a['id']}/", {"reason": "duplicate entry"}, format="json").status_code
        == 204
    )
    c = create(owner, branch=mi, full_name="هدى فتحي السيد", phone_raw="01223334445").json()
    assert c["file_number"] == "MI-000002"


def test_file_number_and_branch_cannot_be_changed_through_the_api_or_the_model(make_user):
    client = client_for(make_user)
    pid = create(client).json()["id"]
    assert (
        client.patch(f"{URL}{pid}/", {"file_number": "MI-999999"}, format="json").status_code == 400
    )
    assert client.patch(f"{URL}{pid}/", {"branch": 2}, format="json").status_code == 400
    patient = Patient.objects.get(pk=pid)
    patient.file_number = "MI-999999"
    with pytest.raises(Exception, match="cannot change"):
        patient.save()


@pytest.mark.django_db(transaction=True)
def test_concurrent_creators_never_get_the_same_number(make_user):
    """Eight threads take numbers at once; every number is unique and gap-free."""
    import threading

    branch = Branch.objects.get(code="MI")
    numbers, errors = [], []

    def worker():
        try:
            with transaction.atomic():
                numbers.append(next_file_number(branch))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert sorted(numbers) == [f"MI-{i:06d}" for i in range(1, 9)]
    assert PatientFileCounter.objects.get(branch=branch).last_number == 8


def test_max_sequence_is_refused_not_wrapped(make_user):
    from apps.core.errors import InvariantViolation

    branch = Branch.objects.get(code="MI")
    PatientFileCounter.objects.create(branch=branch, last_number=999_999)
    with pytest.raises(InvariantViolation):
        next_file_number(branch)


# --- validation -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"phone_raw": "12345"}, "phone_raw"),
        ({"phone_raw": "+441002748815"}, "phone_raw"),
        ({"full_name": "نورهان"}, "full_name"),
        ({"phone2_raw": "0100 274 8815"}, "phone2_raw"),
        ({"birth_date": "2999-01-01"}, "birth_date"),
        ({"birth_date": "1850-01-01"}, "birth_date"),
        ({"national_id": "123"}, "national_id"),
        (
            {
                "national_id": national_id(date(1992, 11, 2), female=True),
                "birth_date": "1990-01-01",
            },
            "birth_date",
        ),
        ({"national_id": national_id(date(1992, 11, 2)), "gender": "female"}, "gender"),
    ],
)
def test_wrong_values_are_rejected_with_the_field_named(make_user, over, field):
    response = create(client_for(make_user), **over)
    assert response.status_code == 400
    assert field in response.json()["error"]["field_errors"]
    assert Patient.objects.count() == 0


def test_missing_required_fields_and_unknown_keys_are_rejected(make_user):
    client = client_for(make_user)
    assert client.post(URL, {"full_name": "x y z"}, format="json").status_code == 400
    assert create(client, hacker="1").status_code == 400
    assert create(client, is_deleted=True).status_code == 400


def test_a_valid_national_id_matching_birth_date_and_gender_is_accepted(make_user):
    nid = national_id(date(1992, 11, 2), female=True)
    response = create(client_for(make_user), national_id=nid)
    assert response.status_code == 201
    assert response.json()["national_id"] == nid


# --- duplicate guard ----------------------------------------------------------------------------
def test_same_phone_in_any_format_is_a_409_with_the_matching_file(make_user):
    client = client_for(make_user)
    first = create(client).json()
    response = create(client, full_name="كريم سيد عبد الحميد", phone_raw="+20 100 274 8815")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "duplicate_patient"
    match = error["details"]["matches"][0]
    assert match["id"] == first["id"] and match["file_number"] == "MI-000001"
    assert match["matched_on"] == ["phone"] and error["details"]["can_override"] is True
    assert Patient.objects.count() == 1


def test_a_family_member_can_share_a_phone_when_confirmed(make_user):
    client = client_for(make_user)
    first = create(client).json()
    ok = create(client, full_name="كريم سيد عبد الحميد", gender="male", family_of=first["id"])
    assert ok.status_code == 201 and ok.json()["family_of"] == first["id"]
    third = create(client, full_name="ليلى سيد عبد الحميد", shared_phone_confirmed=True)
    assert third.status_code == 201 and third.json()["family_of"] is None


def test_a_second_phone_that_matches_is_also_caught(make_user):
    client = client_for(make_user)
    create(client)
    response = create(
        client, full_name="مها حسن علي", phone_raw="01112223334", phone2_raw="01002748815"
    )
    assert response.status_code == 409


def test_same_national_id_is_always_a_409_and_cannot_be_overridden(make_user):
    client = client_for(make_user)
    nid = national_id(date(1992, 11, 2), female=True)
    create(client, national_id=nid)
    response = create(
        client, full_name="نورهان سيد عبد الحميد", phone_raw="01223334445", national_id=nid,
        shared_phone_confirmed=True,
    )  # fmt: skip
    assert response.status_code == 409
    details = response.json()["error"]["details"]
    assert details["can_override"] is False and details["matches"][0]["matched_on"] == [
        "national_id"
    ]


def test_a_duplicate_in_another_branch_is_a_hint_without_identity(make_user):
    sm_client = client_for(make_user, "reception", ("SM",))
    create(sm_client)
    mi_client = client_for(make_user, "reception", ("MI",))
    response = create(mi_client, full_name="شخص آخر تماما", phone_raw="01002748815")
    assert response.status_code == 409
    details = response.json()["error"]["details"]
    assert details["matches"] == []
    assert details["found_in_other_branches"] == [{"branch": "", "matched_on": ["phone"]}]
    assert "MI-" not in str(details) and "SM-000001" not in str(details)


def test_scoped_user_is_blocked_by_other_branch_duplicate_without_learning_the_branch(make_user):
    sm_client = client_for(make_user, "reception", ("SM",))
    create(sm_client)
    mi_client = client_for(make_user, "reception", ("MI",))
    created = create(mi_client, full_name="شخص آخر تماما", phone_raw="01002748815")
    assert created.status_code == 409
    details = created.json()["error"]["details"]
    assert details["can_override"] is True and details["matches"] == []
    assert details["found_in_other_branches"] == [{"branch": "", "matched_on": ["phone"]}]
    assert "SM" not in str(details)
    mine = create(mi_client, full_name="كريم سيد عبد الحميد", phone_raw="01112223334").json()["id"]
    updated = mi_client.patch(f"{URL}{mine}/", {"phone_raw": "01002748815"}, format="json")
    assert updated.status_code == 409
    update_details = updated.json()["error"]["details"]
    assert update_details["found_in_other_branches"] == [{"branch": "", "matched_on": ["phone"]}]
    assert "SM" not in str(update_details)
    search = mi_client.get(URL, {"q": "01002748815"}).json()
    assert search["results"] == [] and search["other_branches"] == [""]
    assert "SM" not in str(search)


def test_scoped_user_gets_one_entry_however_many_other_branch_matches_exist(make_user):
    sm_client = client_for(make_user, "reception", ("SM",))
    create(sm_client)
    create(
        sm_client,
        full_name="كريم سيد عبد الحميد",
        phone_raw="01002748815",
        shared_phone_confirmed=True,
    )
    ns_client = client_for(make_user, "reception", ("NS",))
    create(
        ns_client,
        full_name="منى سيد عبد الحميد",
        phone_raw="01002748815",
        shared_phone_confirmed=True,
    )
    assert Patient.objects.filter(phone="+201002748815").count() == 3
    mi_client = client_for(make_user, "reception", ("MI",))
    created = create(mi_client, full_name="شخص آخر تماما", phone_raw="01002748815")
    assert created.status_code == 409
    hidden = created.json()["error"]["details"]["found_in_other_branches"]
    assert hidden == [{"branch": "", "matched_on": ["phone"]}]
    assert mi_client.get(URL, {"q": "01002748815"}).json()["other_branches"] == [""]


def test_all_branch_user_still_sees_the_branch_of_a_duplicate(make_user):
    sm_client = client_for(make_user, "reception", ("SM",))
    create(sm_client)
    owner = client_for(make_user, "owner", ())
    mi = Branch.objects.get(code="MI").pk
    response = create(owner, branch=mi, full_name="شخص آخر تماما", phone_raw="01002748815")
    assert response.status_code == 409
    details = response.json()["error"]["details"]
    assert details["found_in_other_branches"] == []
    assert [m["branch"] for m in details["matches"]] == ["SM"]
    assert owner.get(URL, {"q": "01002748815"}).json()["other_branches"] == []


def test_soft_deleted_patients_do_not_block_the_same_phone_or_id(make_user):
    owner = client_for(make_user, "owner", ())
    mi = Branch.objects.get(code="MI").pk
    nid = national_id(date(1992, 11, 2), female=True)
    pid = create(owner, branch=mi, national_id=nid).json()["id"]
    owner.delete(f"{URL}{pid}/", {"reason": "entered twice"}, format="json")
    assert create(owner, branch=mi, national_id=nid).status_code == 201


def test_the_database_itself_refuses_a_second_live_file_for_one_national_id(make_user):
    nid = national_id(date(1992, 11, 2), female=True)
    branch = Branch.objects.get(code="MI")
    kw = dict(branch=branch, full_name="a b c", phone_raw="1", phone="+201", gender="male")
    Patient.objects.create(file_number="MI-000001", national_id=nid, **kw)
    with pytest.raises(IntegrityError), transaction.atomic():
        Patient.objects.create(file_number="MI-000002", national_id=nid, **kw)


# --- scoping, permissions -----------------------------------------------------------------------
def test_reception_cannot_read_update_or_delete_a_patient_of_another_branch(make_user):
    sm = client_for(make_user, "reception", ("SM",))
    pid = create(sm).json()["id"]
    mi = client_for(make_user, "reception", ("MI",))
    assert mi.get(f"{URL}{pid}/").status_code == 404
    assert mi.patch(f"{URL}{pid}/", {"notes": "x"}, format="json").status_code == 404
    manager = client_for(make_user, "branch_manager", ("MI",))
    assert manager.delete(f"{URL}{pid}/", {"reason": "x"}, format="json").status_code == 404
    assert mi.get(URL).json()["results"] == []


def test_creating_for_another_branch_is_refused(make_user):
    mi = client_for(make_user, "reception", ("MI",))
    response = create(mi, branch=Branch.objects.get(code="SM").pk)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "branch_not_allowed"
    assert Patient.objects.count() == 0


def test_a_user_with_several_branches_must_choose_one(make_user):
    client = client_for(make_user, "branch_manager", ("MI", "SM"))
    response = create(client)
    assert response.status_code == 400 and response.json()["error"]["code"] == "branch_required"


def test_owner_sees_every_branch(make_user):
    sm = client_for(make_user, "reception", ("SM",))
    create(sm)
    owner = client_for(make_user, "owner", ())
    assert len(owner.get(URL).json()["results"]) == 1


def test_roles_without_the_permission_are_refused(make_user):
    client = client_for(make_user, "warehouse", ("MI",))
    assert client.get(URL).status_code == 403
    assert create(client).status_code == 403
    accountant = client_for(make_user, "accountant", ("MI",))
    assert accountant.get(URL).status_code == 200
    assert create(accountant).status_code == 403


def test_the_company_reviewer_works_the_patient_desk_like_reception(make_user):
    """Youssef, 7 Dec: مراجع شركات holds reception's set whole, so registering and editing a
    patient is his work too - deleting one is not, because reception does not hold that either."""
    reviewer = client_for(make_user, "insurance_auditor", ("MI",))
    created = create(reviewer)
    assert created.status_code == 201, created.json()
    pid = created.json()["id"]
    assert reviewer.get(f"{URL}{pid}/").status_code == 200
    edited = reviewer.patch(f"{URL}{pid}/", {"full_name": "مريم عادل حسن"}, format="json")
    assert edited.status_code == 200, edited.json()
    assert edited.json()["full_name"] == "مريم عادل حسن"
    assert reviewer.delete(f"{URL}{pid}/", {"reason": "x"}, format="json").status_code == 403


def test_only_manager_and_owner_can_delete(make_user):
    reception = client_for(make_user)
    pid = create(reception).json()["id"]
    assert reception.delete(f"{URL}{pid}/", {"reason": "x"}, format="json").status_code == 403
    manager = client_for(make_user, "branch_manager", ("MI",))
    assert manager.delete(f"{URL}{pid}/", {}, format="json").status_code == 400  # reason needed
    assert (
        manager.delete(f"{URL}{pid}/", {"reason": "duplicate file"}, format="json").status_code
        == 204
    )
    assert manager.get(f"{URL}{pid}/").status_code == 404


def test_new_patients_are_refused_in_an_inactive_or_deleted_branch(make_user):
    owner = client_for(make_user, "owner", ())
    hv = Branch.objects.get(code="HV")
    Branch.objects.filter(pk=hv.pk).update(is_active=False)
    response = create(owner, branch=hv.pk)
    assert response.status_code == 409 and response.json()["error"]["code"] == "branch_inactive"
    assert (
        Patient.objects.count() == 0 and not PatientFileCounter.objects.filter(branch=hv).exists()
    )
    Branch.objects.filter(pk=hv.pk).update(is_active=True)
    Branch.objects.get(pk=hv.pk).delete()
    assert create(owner, branch=hv.pk).status_code in (403, 409)


def test_existing_patients_of_a_closed_branch_stay_editable(make_user):
    owner = client_for(make_user, "owner", ())
    mi = Branch.objects.get(code="MI")
    pid = create(owner, branch=mi.pk).json()["id"]
    Branch.objects.filter(pk=mi.pk).update(is_active=False)
    assert owner.patch(f"{URL}{pid}/", {"notes": "closing note"}, format="json").status_code == 200


# --- update, delete, audit ------------------------------------------------------------------------
def test_update_changes_only_sent_fields_and_audits_before_and_after(make_user):
    client = client_for(make_user, "doctor")
    pid = create(client).json()["id"]
    response = client.patch(
        f"{URL}{pid}/",
        {"allergies": "بنسلين", "is_smoker": False, "phone_raw": "01223334445"},
        format="json",
    )
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["allergies"] == "بنسلين" and body["phone"] == "+201223334445"
    assert body["full_name"] == "نورهان سيد عبد الحميد"
    log = AuditLog.objects.filter(object_type="patient", action="update").get()
    assert log.before["allergies"] == "" and log.after["allergies"] == "بنسلين"
    assert log.before["phone"] == "+201002748815" and log.after["phone"] == "+201223334445"
    assert "full_name" not in log.after  # only what changed
    assert log.branch.code == "MI" and log.actor is not None


def test_a_no_op_update_writes_no_audit_row(make_user):
    client = client_for(make_user)
    pid = create(client).json()["id"]
    before = AuditLog.objects.count()
    client.patch(f"{URL}{pid}/", {"notes": ""}, format="json")
    assert AuditLog.objects.count() == before


def test_create_and_delete_are_audited(make_user):
    manager = client_for(make_user, "branch_manager", ("MI",))
    pid = create(manager).json()["id"]
    created = AuditLog.objects.get(object_type="patient", action="create")
    assert created.after["file_number"] == "MI-000001" and created.object_id == str(pid)
    manager.delete(f"{URL}{pid}/", {"reason": "entered by mistake"}, format="json")
    deleted = AuditLog.objects.get(object_type="patient", action="soft_delete")
    assert deleted.reason == "entered by mistake" and deleted.before["file_number"] == "MI-000001"
    row = Patient.all_objects.get(pk=pid)
    assert row.is_deleted and row.deleted_by is not None and row.deleted_at is not None


def test_updating_to_another_patients_phone_or_id_is_a_409(make_user):
    client = client_for(make_user)
    create(client)
    other = create(client, full_name="كريم سيد عبد الحميد", phone_raw="01112223334").json()["id"]
    assert (
        client.patch(f"{URL}{other}/", {"phone_raw": "01002748815"}, format="json").status_code
        == 409
    )
    ok = client.patch(
        f"{URL}{other}/",
        {"phone_raw": "01002748815", "shared_phone_confirmed": True},
        format="json",
    )
    assert ok.status_code == 200


def test_a_patient_can_keep_their_own_phone_on_update(make_user):
    client = client_for(make_user)
    pid = create(client).json()["id"]
    assert (
        client.patch(f"{URL}{pid}/", {"phone_raw": "+201002748815"}, format="json").status_code
        == 200
    )


def test_the_real_routes_are_registered_and_guarded(make_user):
    from apps.patients.api import urls

    names = {p.name for p in urls.urlpatterns}
    assert {"patient-list", "patient-detail"} <= names
    assert {
        "patient-xrays",
        "patient-xray-file",
        "patient-xray-delete",
        "patient-prescriptions",
        "patient-consents",
        "patient-consent-signature",
        "patient-audit",
    } <= names


# --- concurrency through the real create path -------------------------------------------------
def _as_service_data(data):
    return {**data, "birth_date": date.fromisoformat(data["birth_date"])}


def _run_parallel(user, payloads):
    import threading

    from apps.core.errors import DomainError
    from apps.patients.services.patients import create_patient

    results, errors = [], []

    def worker(data):
        try:
            results.append(create_patient(user=user, data=_as_service_data(data)).file_number)
        except DomainError as exc:
            errors.append(exc)
        except Exception as exc:  # pragma: no cover - reported by the assertion
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(d,)) for d in payloads]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results, errors


@pytest.mark.django_db(transaction=True)
def test_parallel_creates_with_different_phones_get_distinct_gap_free_numbers(make_user):
    user = make_user("reception", ["MI"])
    data = [payload(phone_raw=f"010027488{i:02d}") for i in range(6)]
    numbers, errors = _run_parallel(user, data)
    assert not errors, errors
    assert sorted(numbers) == [f"MI-{i:06d}" for i in range(1, 7)]


@pytest.mark.django_db(transaction=True)
def test_same_phone_submitted_in_parallel_creates_exactly_one_patient(make_user):
    from apps.core.errors import DomainError

    user = make_user("reception", ["MI"])
    numbers, errors = _run_parallel(user, [payload() for _ in range(6)])
    assert len(numbers) == 1, (numbers, errors)
    assert len(errors) == 5 and all(isinstance(e, DomainError) for e in errors)
    assert Patient.objects.count() == 1
    assert PatientFileCounter.objects.get(branch__code="MI").last_number == 1


# --- card coverage (MONEY-RULES 33) -----------------------------------------------------------
def _company(name="شركة النيل"):
    from apps.insurance.models import Company

    return Company.objects.create(name=name)


def test_a_corporate_patient_is_fully_covered_by_default(make_user):
    """The usual company patient: the company carries the whole price (Youssef 59382664)."""
    company = _company()
    client = client_for(make_user)
    r = create(
        client,
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0042",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["coverage_percent"] == "100.00"
    assert Patient.objects.get(pk=r.json()["id"]).coverage_percent_bp == 10_000


def test_a_card_can_cover_only_part_of_the_price(make_user):
    company = _company()
    client = client_for(make_user)
    r = create(
        client,
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0043",
        coverage_percent="80.00",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["coverage_percent"] == "80.00"
    assert Patient.objects.get(pk=r.json()["id"]).coverage_percent_bp == 8_000
    read = client.get(f"{URL}{r.json()['id']}/")
    assert read.json()["coverage_percent"] == "80.00"


def test_a_cash_patient_is_never_covered_by_a_company(make_user):
    client = client_for(make_user)
    assert create(client).json()["coverage_percent"] == "100.00"
    refused = create(
        client, full_name="هدى فتحي السيد", phone_raw="01223334445", coverage_percent="80.00"
    )
    assert refused.status_code == 400, refused.json()
    assert "coverage_percent" in refused.json()["error"]["field_errors"]


def test_coverage_above_a_hundred_percent_is_refused(make_user):
    company = _company()
    client = client_for(make_user)
    r = create(
        client,
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0044",
        coverage_percent="120.00",
    )
    assert r.status_code == 400, r.json()
    assert "coverage_percent" in r.json()["error"]["field_errors"]


# --- switching payers and changing the card's coverage (MONEY-RULES 26, 33) -------------------
def _corporate(make_user, coverage="60.00", role="reception"):
    from apps.insurance.models import Company

    company = Company.objects.create(name=f"شركة {coverage}")
    client = client_for(make_user, role=role)
    r = create(
        client,
        payer_type="corporate",
        company=company.pk,
        medical_card_number="NC-2026-0050",
        coverage_percent=coverage,
    )
    assert r.status_code == 201, r.json()
    return client, r.json()


def test_a_corporate_patient_switched_to_cash_is_fully_charged_again(make_user):
    client, patient = _corporate(make_user, role="branch_manager")
    assert patient["coverage_percent"] == "60.00"
    r = client.patch(
        f"{URL}{patient['id']}/",
        {"payer_type": "cash", "payer_change_reason": "ترك الشركة"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    assert r.json()["coverage_percent"] == "100.00"
    assert Patient.objects.get(pk=patient["id"]).coverage_percent_bp == 10_000


def test_cash_and_back_to_a_company_starts_from_a_hundred_percent(make_user):
    from apps.insurance.models import Company

    client, patient = _corporate(make_user, role="branch_manager")
    assert (
        client.patch(
            f"{URL}{patient['id']}/",
            {"payer_type": "cash", "payer_change_reason": "ترك الشركة"},
            format="json",
        ).status_code
        == 200
    )
    other = Company.objects.create(name="شركة العودة")
    back = client.patch(
        f"{URL}{patient['id']}/",
        {
            "payer_type": "corporate",
            "company": other.pk,
            "medical_card_number": "NC-2026-0051",
            "payer_change_reason": "عودة للشركة",
        },
        format="json",
    )
    assert back.status_code == 200, back.json()
    assert back.json()["coverage_percent"] == "100.00"


def test_changing_the_coverage_needs_a_reason_and_is_audited(make_user):
    client, patient = _corporate(make_user, role="branch_manager")
    url = f"{URL}{patient['id']}/"
    refused = client.patch(url, {"coverage_percent": "80.00"}, format="json")
    assert refused.status_code == 400, refused.json()
    assert "payer_change_reason" in refused.json()["error"]["field_errors"]
    changed = client.patch(
        url, {"coverage_percent": "80.00", "payer_change_reason": "خطاب الشركة"}, format="json"
    )
    assert changed.status_code == 200, changed.json()
    assert changed.json()["coverage_percent"] == "80.00"
    row = AuditLog.objects.filter(object_type="patient", object_id=patient["id"]).latest("pk")
    assert row.reason == "خطاب الشركة"
    assert row.before["coverage_percent_bp"] == 6_000 and row.after["coverage_percent_bp"] == 8_000


def test_the_coverage_cannot_move_while_a_draft_invoice_is_open(make_user):
    from apps.billing.models import Invoice, InvoiceStatus, Shift
    from apps.billing.services.common import today_cairo

    client, patient = _corporate(make_user, role="branch_manager")
    row = Patient.objects.get(pk=patient["id"])
    shift = Shift.objects.create(
        branch=row.branch,
        user=make_user("reception", ["MI"]),
        opened_at="2026-12-04T09:00:00Z",
    )
    Invoice.objects.create(
        patient=row,
        doctor=make_user("doctor", ["MI"]),
        shift=shift,
        branch=row.branch,
        status=InvoiceStatus.DRAFT,
        invoice_date=today_cairo(),
        payer_type="corporate",
        company=row.company,
        medical_card_number=row.medical_card_number,
    )
    refused = client.patch(
        f"{URL}{patient['id']}/",
        {"coverage_percent": "80.00", "payer_change_reason": "خطاب الشركة"},
        format="json",
    )
    assert refused.status_code == 409, refused.json()
    assert refused.json()["error"]["code"] == "payer_change_with_draft"
