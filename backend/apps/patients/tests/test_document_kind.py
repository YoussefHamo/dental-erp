"""The kind on a document (spec 04, point 9).

The approval or the transfer letter is uploaded into the patient's documents with no approval
number and no letter number, so the kind is the one thing that makes a letter findable among the
x-rays. The file's own format stays a separate fact: a transfer letter is usually a PDF.
"""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import AuditLog
from apps.patients.models import DocumentKind, PatientDocument
from apps.patients.tests.helpers import client_for, payload

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PDF = b"%PDF-1.4\n" + b"\x00" * 60


def make_patient(client) -> int:
    response = client.post("/api/v1/patients/", payload(), format="json")
    assert response.status_code == 201, response.json()
    return response.json()["id"]


def upload(client, patient_id: int, body: bytes, name: str, **fields):
    data = {"file": SimpleUploadedFile(name, body), **fields}
    return client.post(f"/api/v1/patients/{patient_id}/xrays/", data, format="multipart")


def test_a_transfer_letter_is_read_back_as_a_letter(make_user):
    reception = client_for(make_user, "doctor")
    patient_id = make_patient(reception)
    made = upload(reception, patient_id, PDF, "transfer.pdf", kind=DocumentKind.TRANSFER_LETTER)
    assert made.status_code == 201, made.json()
    body = made.json()
    assert body["kind"] == DocumentKind.TRANSFER_LETTER
    assert body["file_kind"] == "pdf"

    listed = reception.get(f"/api/v1/patients/{patient_id}/xrays/")
    assert listed.status_code == 200, listed.json()
    row = listed.json()["results"][0]
    assert (row["kind"], row["file_kind"]) == (DocumentKind.TRANSFER_LETTER, "pdf")


def test_an_upload_that_names_no_kind_is_an_xray(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    made = upload(doctor, patient_id, JPG, "panorama.jpg")
    assert made.status_code == 201, made.json()
    assert made.json()["kind"] == DocumentKind.IMAGING
    assert made.json()["file_kind"] == "image"


def test_a_kind_outside_the_list_is_refused(make_user):
    doctor = client_for(make_user, "doctor")
    patient_id = make_patient(doctor)
    refused = upload(doctor, patient_id, JPG, "panorama.jpg", kind="letter")
    assert refused.status_code == 400, refused.json()
    assert not PatientDocument.objects.exists()


def test_the_audit_row_carries_the_kind(make_user):
    reception = client_for(make_user, "doctor")
    patient_id = make_patient(reception)
    made = upload(reception, patient_id, PDF, "approval.pdf", kind=DocumentKind.APPROVAL_LETTER)
    assert made.status_code == 201, made.json()
    row = AuditLog.objects.filter(object_type="patient_document").latest("id")
    assert row.after["kind"] == DocumentKind.APPROVAL_LETTER
