from __future__ import annotations

import pytest

from apps.core.errors import ValidationFailed
from apps.core.models import AuditAction, AuditLog, RoleCode
from apps.patients.models import Patient
from apps.patients.normalize import normalize_name, normalize_phone


@pytest.mark.parametrize(
    "raw",
    [
        "01001234567",
        "0100 123 4567",
        "+201001234567",
        "00201001234567",
        "201001234567",
        "٠١٠٠١٢٣٤٥٦٧",
        "(0100)-123-4567",
    ],
)
def test_normalize_phone_canonical(raw):
    assert normalize_phone(raw) == "+201001234567"


@pytest.mark.parametrize("bad", ["", "0100", "01301234567", "+441001234567", "abc"])
def test_normalize_phone_rejects_invalid(bad):
    with pytest.raises(ValidationFailed):
        normalize_phone(bad)


def test_normalize_name_unifies_arabic_variants():
    assert normalize_name("  أَحمد  إبراهيم ") == normalize_name("احمد ابراهيم")
    assert normalize_name("فاطمة") == normalize_name("فاطمه")
    assert normalize_name("منى") == normalize_name("مني")


def test_create_patient_numbers_audits_and_duplicate_guard(seeded, make_user, auth_client):
    rec, _ = make_user(role=RoleCode.RECEPTION, branches=["MI"])
    client = auth_client(rec)
    mi_id = seeded["MI"].pk

    r1 = client.post(
        "/api/v1/patients/",
        {"branch": mi_id, "full_name": "أحمد علي (DEMO)", "phone": "01001112223"},
        format="json",
    )
    assert r1.status_code == 201
    assert r1.json()["file_number"] == "MI-00001"
    assert r1.json()["phone"] == "+201001112223"
    assert AuditLog.objects.filter(
        actor=rec, action=AuditAction.CREATE, resource_type="patient"
    ).exists()

    dup = client.post(
        "/api/v1/patients/",
        {"branch": mi_id, "full_name": "سالم أحمد (DEMO)", "phone": "+201001112223"},
        format="json",
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "duplicate_phone"
    assert dup.json()["error"]["field_errors"]["existing_patient_name"] == ["أحمد علي (DEMO)"]

    fam = client.post(
        "/api/v1/patients/",
        {
            "branch": mi_id,
            "full_name": "سالم أحمد (DEMO)",
            "phone": "٠١٠٠١١١٢٢٢٣",
            "allow_duplicate_phone": True,
        },
        format="json",
    )
    assert fam.status_code == 201
    assert fam.json()["file_number"] == "MI-00002"
    assert Patient.objects.count() == 2


def test_search_matches_arabic_variants_and_phone(seeded, make_user, auth_client):
    rec, _ = make_user(role=RoleCode.RECEPTION, branches=["MI"])
    client = auth_client(rec)
    mi_id = seeded["MI"].pk
    client.post(
        "/api/v1/patients/",
        {"branch": mi_id, "full_name": "فاطمة إبراهيم (DEMO)", "phone": "01223334445"},
        format="json",
    )
    by_name = client.get(f"/api/v1/patients/?branch={mi_id}&q=فاطمه ابراهيم")
    assert by_name.status_code == 200
    assert len(by_name.json()["results"]) == 1

    by_phone = client.get(f"/api/v1/patients/?branch={mi_id}&q=3334445")
    assert by_phone.status_code == 200
    assert len(by_phone.json()["results"]) == 1

    bad_branch = client.get("/api/v1/patients/?branch=abc")
    assert bad_branch.status_code == 400


def test_patient_cross_branch_idor_and_role_matrix(seeded, make_user, auth_client):
    mi_id, sm_id = seeded["MI"].pk, seeded["SM"].pk
    rec_mi, _ = make_user(role=RoleCode.RECEPTION, branches=["MI"])
    doc_mi, _ = make_user(role=RoleCode.DOCTOR, branches=["MI"])

    # Cross-branch search returns 404 (masked IDOR)
    assert auth_client(rec_mi).get(f"/api/v1/patients/?branch={sm_id}").status_code == 404
    assert (
        auth_client(rec_mi)
        .post(
            "/api/v1/patients/",
            {"branch": sm_id, "full_name": "مريض سموحة", "phone": "01009998887"},
            format="json",
        )
        .status_code
        == 404
    )

    # Doctor can view, cannot create (403)
    assert auth_client(doc_mi).get(f"/api/v1/patients/?branch={mi_id}").status_code == 200
    assert (
        auth_client(doc_mi)
        .post(
            "/api/v1/patients/",
            {"branch": mi_id, "full_name": "مريض جديد", "phone": "01009998886"},
            format="json",
        )
        .status_code
        == 403
    )
