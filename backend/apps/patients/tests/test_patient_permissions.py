"""Who sees which part of the patient file (spec 03-roles) and service-layer branch limits."""

import pytest

from apps.core.errors import NotFoundInBranch
from apps.patients.models import Patient
from apps.patients.services import patients as service
from apps.patients.tests.helpers import client_for, payload

URL = "/api/v1/patients/"
MEDICAL = {
    "allergies",
    "chronic_conditions",
    "current_medication",
    "is_pregnant",
    "is_smoker",
    "medical_notes",
}


@pytest.fixture
def patient_id(make_user):
    doctor = client_for(make_user, "doctor")
    created = doctor.post(
        URL,
        payload(
            allergies="بنسلين", is_pregnant=True, notes="يدفع كاش", national_id="29211020212345"
        ),
        format="json",
    )
    assert created.status_code == 201, created.json()
    return created.json()["id"]


def test_accountant_gets_identity_but_no_medical_file_and_a_masked_national_id(
    make_user, patient_id
):
    body = client_for(make_user, "accountant").get(f"{URL}{patient_id}/").json()
    assert not MEDICAL & set(body)
    assert body["has_medical_alerts"] is True and body["can_read_medical"] is False
    assert "notes" not in body
    assert body["national_id"] == "**********2345"
    assert body["full_name"] and body["phone"] and body["file_number"]


def test_reception_sees_the_full_national_id_and_notes_but_no_medical_file(make_user, patient_id):
    body = client_for(make_user, "reception").get(f"{URL}{patient_id}/").json()
    assert not MEDICAL & set(body)
    assert body["national_id"] == "29211020212345" and body["notes"] == "يدفع كاش"
    assert body["has_medical_alerts"] is True


@pytest.mark.parametrize("role", ["doctor", "branch_manager", "owner"])
def test_medical_roles_get_the_medical_file(make_user, patient_id, role):
    body = (
        client_for(make_user, role, ("MI",) if role != "owner" else ())
        .get(f"{URL}{patient_id}/")
        .json()
    )
    assert MEDICAL <= set(body)
    assert body["allergies"] == "بنسلين" and body["is_pregnant"] is True


def test_search_rows_carry_no_medical_data(make_user, patient_id):
    rows = client_for(make_user, "accountant").get(URL, {"q": "نورهان"}).json()["results"]
    assert rows and not MEDICAL & set(rows[0])


def test_reception_cannot_write_the_medical_file(make_user, patient_id):
    client = client_for(make_user, "reception")
    response = client.patch(f"{URL}{patient_id}/", {"allergies": "لا شيء"}, format="json")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "medical_not_allowed"
    assert Patient.objects.get(pk=patient_id).allergies == "بنسلين"
    # Re-sending the stored value, or editing identity only, is fine.
    ok = client.patch(
        f"{URL}{patient_id}/", {"allergies": "بنسلين", "address": "ميامي"}, format="json"
    )
    assert ok.status_code == 200
    created = client.post(URL, payload(phone_raw="01223334445", allergies="x"), format="json")
    assert created.status_code == 403


def test_accountant_cannot_write_at_all(make_user, patient_id):
    response = client_for(make_user, "accountant").patch(
        f"{URL}{patient_id}/", {"address": "x"}, format="json"
    )
    assert response.status_code == 403


# --- service layer limits to the user's branches, not only the view ---------------------------
def test_service_writes_refuse_a_patient_outside_the_users_branches(make_user, patient_id):
    smouha_doctor = make_user("doctor", ["SM"])
    patient = Patient.objects.get(pk=patient_id)
    with pytest.raises(NotFoundInBranch):
        service.update_patient(user=smouha_doctor, patient=patient, changes={"address": "x"})
    with pytest.raises(NotFoundInBranch):
        service.delete_patient(user=smouha_doctor, patient=patient, reason="x")
    assert Patient.objects.get(pk=patient_id).address == ""


def test_a_patch_racing_a_delete_is_a_404_not_a_500(make_user, patient_id):
    owner = client_for(make_user, "owner", ())
    patient = Patient.objects.get(pk=patient_id)
    owner_user = make_user("owner", [])
    service.delete_patient(user=owner_user, patient=patient, reason="تكرار")
    with pytest.raises(NotFoundInBranch):
        service.update_patient(user=owner_user, patient=patient, changes={"address": "x"})
    assert owner.patch(f"{URL}{patient_id}/", {"address": "x"}, format="json").status_code == 404


def test_object_does_not_exist_maps_to_404(monkeypatch, make_user, patient_id):
    def vanish(**_):
        raise Patient.DoesNotExist

    monkeypatch.setattr(service, "update_patient", vanish)
    response = client_for(make_user, "doctor").patch(
        f"{URL}{patient_id}/", {"address": "x"}, format="json"
    )
    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


# --- review leftovers --------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["is_pregnant", "is_smoker"])
def test_false_is_not_the_same_as_unset_for_a_role_without_medical_access(make_user, field):
    client = client_for(make_user, "reception")
    created = client.post(URL, payload(), format="json").json()["id"]
    patched = client.patch(f"{URL}{created}/", {field: False}, format="json")
    assert patched.status_code == 403
    assert (
        client.post(
            URL, payload(phone_raw="01223334445", **{field: False}), format="json"
        ).status_code
        == 403
    )
    # An empty value on an unset field is still fine.
    assert (
        client.patch(f"{URL}{created}/", {field: None, "allergies": ""}, format="json").status_code
        == 200
    )


def test_a_medical_refusal_is_audited_as_a_permission_denial(make_user, patient_id):
    from apps.core.models import AuditLog

    client_for(make_user, "reception").patch(
        f"{URL}{patient_id}/", {"allergies": "x"}, format="json"
    )
    assert AuditLog.objects.filter(action="permission_denied").count() == 1


def test_audit_readers_without_medical_access_get_no_clinical_keys(make_user, patient_id):
    from apps.core.audit_redaction import GUARDED_FIELDS, redact
    from apps.core.models import AuditLog

    row = AuditLog.objects.filter(object_type="patient", action="create").get()
    assert row.after["allergies"] == "بنسلين"  # stored in full
    guarded = GUARDED_FIELDS["patient"][1]
    accountant = make_user("accountant", ["MI"])
    doctor = make_user("doctor", ["MI"])
    assert not guarded & set(redact("patient", row.after, accountant))
    assert guarded <= set(redact("patient", row.after, doctor))
    assert redact("patient", None, accountant) is None
    assert redact("branch", {"allergies": "kept"}, accountant) == {"allergies": "kept"}


def test_the_audit_endpoint_applies_the_redaction(make_user, patient_id, monkeypatch):
    from apps.core import audit_redaction

    def rows(role, branches):
        body = client_for(make_user, role, branches).get(
            "/api/v1/audit-logs/", {"object_type": "patient"}
        )
        return next(r for r in body.json()["results"] if r["action"] == "create")

    assert "allergies" in rows("owner", ())["after"]
    # Make the guard demand a permission the branch manager lacks: the same endpoint now redacts.
    guarded = audit_redaction.GUARDED_FIELDS["patient"][1]
    monkeypatch.setitem(audit_redaction.GUARDED_FIELDS, "patient", ("branches.manage", guarded))
    assert not guarded & set(rows("branch_manager", ("MI",))["after"])


def test_medication_alone_raises_the_alert_flag(make_user):
    doctor = client_for(make_user, "doctor")
    pid = doctor.post(URL, payload(current_medication="وارفارين"), format="json").json()["id"]
    assert (
        client_for(make_user, "accountant").get(f"{URL}{pid}/").json()["has_medical_alerts"] is True
    )
