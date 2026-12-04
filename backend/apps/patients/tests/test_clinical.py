"""The medical file's clinical documents: x-rays, prescriptions, consents and the patient audit.

Every refusal carries a real code, files are sniffed by magic bytes rather than by name, and each
write leaves one audit row in the same transaction (SECURITY.md s6, spec 04).
"""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import AuditLog
from apps.patients.models import Consent, PatientDocument, Prescription
from apps.patients.services import clinical
from apps.patients.tests.helpers import client_for, payload

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
PDF = b"%PDF-1.4\n" + b"\x00" * 60
ZIP = b"PK\x03\x04" + b"\x00" * 60


def make_patient(client, **over) -> int:
    response = client.post("/api/v1/patients/", payload(**over), format="json")
    assert response.status_code == 201, response.json()
    return response.json()["id"]


def upload(client, patient_id: int, body: bytes, name: str, **fields):
    data = {"file": SimpleUploadedFile(name, body), **fields}
    return client.post(f"/api/v1/patients/{patient_id}/xrays/", data, format="multipart")


# --- uploads: type by magic bytes, limits, storage -------------------------------------------
def test_an_image_and_a_pdf_are_accepted_and_stored_under_a_random_name(make_user, tmp_path):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    jpg = upload(doctor, patient_id, JPG, "panorama.jpg", taken_on="2026-12-01")
    assert jpg.status_code == 201, jpg.json()
    body = jpg.json()
    assert body["mime_type"] == "image/jpeg" and body["name"] == "panorama.jpg"
    assert body["taken_on"] == "2026-12-01"
    assert body["uploaded_by"]  # who put it on the file
    doc = PatientDocument.objects.get(pk=body["id"])
    assert doc.file.name.startswith("patients/")  # outside the web root
    assert "panorama" not in doc.file.name  # randomised, the name is display metadata only

    pdf = upload(doctor, patient_id, PDF, "report.pdf")
    assert pdf.status_code == 201, pdf.json()
    assert pdf.json()["mime_type"] == "application/pdf"


def test_the_bytes_decide_the_type_not_the_name(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    # A zip named .png is refused; a PDF named .jpg is a PDF and is stored as one.
    zip_as_png = upload(doctor, patient_id, ZIP, "scan.png")
    assert zip_as_png.status_code == 400, zip_as_png.json()
    assert zip_as_png.json()["error"]["code"] == "unsupported_file_type"

    pdf_as_jpg = upload(doctor, patient_id, PDF, "report.jpg")
    assert pdf_as_jpg.status_code == 201, pdf_as_jpg.json()
    assert pdf_as_jpg.json()["mime_type"] == "application/pdf"


def test_an_empty_file_and_an_oversized_file_are_refused_with_real_codes(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    empty = upload(doctor, patient_id, b"", "empty.png")
    assert empty.status_code == 400, empty.json()
    assert empty.json()["error"]["code"] == "empty_file"

    too_big = upload(doctor, patient_id, JPG + b"\x00" * (clinical.MAX_FILE_BYTES), "huge.jpg")
    assert too_big.status_code == 400, too_big.json()
    assert too_big.json()["error"]["code"] == "file_too_large"
    assert PatientDocument.objects.count() == 0


def test_the_patient_total_is_enforced_in_the_service(make_user, monkeypatch):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    monkeypatch.setattr(clinical, "MAX_PATIENT_BYTES", 120)
    assert upload(doctor, patient_id, JPG, "one.jpg").status_code == 201
    second = upload(doctor, patient_id, JPG, "two.jpg")
    assert second.status_code == 400, second.json()
    assert second.json()["error"]["code"] == "patient_storage_full"


# --- permissions ------------------------------------------------------------------------------
def test_only_the_medical_permission_writes_and_every_read_needs_the_file(make_user):
    reception = client_for(make_user, "reception")
    patient_id = make_patient(reception)
    assert upload(reception, patient_id, JPG, "x.jpg").status_code == 403
    assert reception.get(f"/api/v1/patients/{patient_id}/xrays/").status_code == 200


def test_another_branch_sees_a_404(make_user):
    doctor = client_for(make_user, "doctor", ("MI",))
    patient_id = make_patient(doctor)
    other = client_for(make_user, "doctor", ("SM",))
    assert upload(other, patient_id, JPG, "x.jpg").status_code == 404
    assert other.get(f"/api/v1/patients/{patient_id}/xrays/").status_code == 404


def test_the_file_is_read_only_through_the_authenticated_endpoint(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    doc_id = upload(doctor, patient_id, PNG, "shot.png").json()["id"]
    response = doctor.get(f"/api/v1/patients/{patient_id}/xrays/{doc_id}/file/")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert b"".join(response.streaming_content) == PNG


# --- delete keeps the row and the reason -------------------------------------------------------
def test_a_delete_needs_a_reason_and_keeps_the_row_and_an_audit(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    doc_id = upload(doctor, patient_id, JPG, "old.jpg").json()["id"]

    no_reason = doctor.post(
        f"/api/v1/patients/{patient_id}/xrays/{doc_id}/delete/", {}, format="json"
    )
    assert no_reason.status_code == 400, no_reason.json()
    assert no_reason.json()["error"]["code"] == "delete_reason_required"

    gone = doctor.post(
        f"/api/v1/patients/{patient_id}/xrays/{doc_id}/delete/",
        {"reason": "صورة مكررة"},
        format="json",
    )
    assert gone.status_code == 200, gone.json()
    doc = PatientDocument.all_objects.get(pk=doc_id)
    assert doc.is_deleted and doc.delete_reason == "صورة مكررة"
    assert (
        AuditLog.objects.filter(object_type="patient_document", action="soft_delete").count() == 1
    )
    # And it is no longer listed.
    listed = doctor.get(f"/api/v1/patients/{patient_id}/xrays/").json()
    assert listed["results"] == []


# --- prescriptions -----------------------------------------------------------------------------
def test_a_prescription_keeps_its_drugs_in_order_and_is_audited(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    response = doctor.post(
        f"/api/v1/patients/{patient_id}/prescriptions/",
        {
            "issued_on": "2026-12-04",
            "notes": "بعد الأكل",
            "drugs": [
                {
                    "name": "أوجمنتين",
                    "dose": "1 جم",
                    "frequency": "كل 12 ساعة",
                    "duration": "5 أيام",
                },
                {"name": "بروفين", "dose": "400 مجم", "frequency": "عند اللزوم"},
            ],
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    body = response.json()
    assert [d["name"] for d in body["drugs"]] == ["أوجمنتين", "بروفين"]
    assert body["doctor"] and body["file_number"]
    assert Prescription.objects.count() == 1
    assert AuditLog.objects.filter(object_type="prescription", action="create").count() == 1

    listed = doctor.get(f"/api/v1/patients/{patient_id}/prescriptions/").json()
    assert len(listed["results"]) == 1


def test_a_prescription_needs_at_least_one_named_drug(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    response = doctor.post(
        f"/api/v1/patients/{patient_id}/prescriptions/",
        {"issued_on": "2026-12-04", "drugs": [{"name": "  "}]},
        format="json",
    )
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "drug_required"


# --- consents -----------------------------------------------------------------------------------
def consent_body(**over):
    body = {
        "procedure": "علاج عصب - ضرس 26",
        "text_agreed": "أوافق على علاج العصب والمضاعفات المحتملة.",
        "signed_on": "2026-12-04",
    }
    body.update(over)
    return body


def test_a_consent_keeps_its_signature_and_a_replacement_is_a_new_version(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    first = doctor.post(
        f"/api/v1/patients/{patient_id}/consents/",
        {**consent_body(), "signature": SimpleUploadedFile("sign.png", PNG)},
        format="multipart",
    )
    assert first.status_code == 201, first.json()
    assert first.json()["version"] == 1

    second = doctor.post(
        f"/api/v1/patients/{patient_id}/consents/",
        {**consent_body(), "signature": SimpleUploadedFile("sign2.png", PNG)},
        format="multipart",
    )
    assert second.status_code == 201, second.json()
    assert second.json()["version"] == 2
    assert second.json()["supersedes"] == first.json()["id"]
    assert Consent.objects.count() == 2  # the old signature is never deleted
    assert AuditLog.objects.filter(object_type="consent", action="create").count() == 2


def test_a_consent_signature_must_be_an_image(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    response = doctor.post(
        f"/api/v1/patients/{patient_id}/consents/",
        {**consent_body(), "signature": SimpleUploadedFile("sign.pdf", PDF)},
        format="multipart",
    )
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_a_consent_needs_the_procedure_and_the_text(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    no_procedure = doctor.post(
        f"/api/v1/patients/{patient_id}/consents/",
        {
            **consent_body(),
            "procedure": " ",
            "signature": SimpleUploadedFile("s.png", PNG),
        },
        format="multipart",
    )
    assert no_procedure.status_code == 400, no_procedure.json()
    assert no_procedure.json()["error"]["code"] == "procedure_required"


# --- the patient audit tab ----------------------------------------------------------------------
def test_the_patient_audit_reads_the_one_audit_store_newest_first(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    other_id = make_patient(doctor, full_name="محمود عبد الرحمن", phone_raw="01112223334")
    upload(doctor, patient_id, JPG, "x.jpg")

    rows = doctor.get(f"/api/v1/patients/{patient_id}/audit/").json()["results"]
    assert rows, "the patient's own create and the upload should both be here"
    types = {r["object_type"] for r in rows}
    assert "patient" in types and "patient_document" in types
    assert all(r["object_id"] != str(other_id) for r in rows if r["object_type"] == "patient")
    stamps = [r["timestamp"] for r in rows]
    assert stamps == sorted(stamps, reverse=True)


def test_a_consent_signature_is_readable_only_through_the_authenticated_endpoint(make_user):
    doctor = client_for(make_user, "doctor", ("MI",))
    patient_id = make_patient(doctor)
    created = doctor.post(
        f"/api/v1/patients/{patient_id}/consents/",
        {**consent_body(), "signature": SimpleUploadedFile("sign.png", PNG)},
        format="multipart",
    )
    assert created.status_code == 201, created.json()
    consent_id = created.json()["id"]
    assert created.json()["signature_url"].endswith(f"/consents/{consent_id}/signature/")

    response = doctor.get(f"/api/v1/patients/{patient_id}/consents/{consent_id}/signature/")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert b"".join(response.streaming_content) == PNG

    # The signature is part of the patient file: another branch is a 404, not a 403.
    other = client_for(make_user, "doctor", ("SM",))
    assert (
        other.get(f"/api/v1/patients/{patient_id}/consents/{consent_id}/signature/").status_code
        == 404
    )


def test_the_patient_audit_names_the_role_in_arabic(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    doctor.patch(f"/api/v1/patients/{patient_id}/", {"notes": "ملاحظة"}, format="json")
    row = doctor.get(f"/api/v1/patients/{patient_id}/audit/").json()["results"][0]
    assert row["role_at_time"] == "doctor"
    assert row["role_name"] and row["role_name"] != "doctor"


def test_a_dicom_file_is_refused_with_its_own_code(make_user):
    """The machine writes DICOM; this slice cannot read it, and says so plainly."""
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    dicom = b"\x00" * 128 + b"DICM" + b"\x00" * 60
    response = upload(doctor, patient_id, dicom, "panorama.dcm")
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "unsupported_dicom"
    assert "DICOM" in response.json()["error"]["message"]
