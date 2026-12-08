"""DICOM x-rays: uncompressed files are read, previewed and kept byte for byte (SECURITY.md s6).

Every fixture is built here with pydicom from synthetic pixels; no real patient file is committed.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

import numpy as np
import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from pydicom.dataelem import DataElement
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.encaps import encapsulate
from pydicom.uid import (
    ExplicitVRBigEndian,
    ExplicitVRLittleEndian,
    ImplicitVRLittleEndian,
    JPEGBaseline8Bit,
    SecondaryCaptureImageStorage,
    generate_uid,
)

from apps.patients.models import PatientDocument
from apps.patients.services import clinical, dicom
from apps.patients.tests.helpers import client_for
from apps.patients.tests.test_clinical import JPG, make_patient, upload

pytestmark = pytest.mark.django_db

SECRET_NAME = "ZZQX^SECRETNAME"
SECRET_ID = "ZZQX-ID-99172"


def build(
    pixels: np.ndarray,
    *,
    photometric="MONOCHROME2",
    bits=16,
    syntax=ExplicitVRLittleEndian,
    frames=1,
    **tags,
) -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = syntax
    little = syntax != ExplicitVRBigEndian
    ds = FileDataset(
        None,
        {},
        file_meta=meta,
        preamble=b"\x00" * 128,
        is_implicit_VR=syntax == ImplicitVRLittleEndian,
        is_little_endian=little,
    )
    ds.SOPClassUID = SecondaryCaptureImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.PatientName = SECRET_NAME
    ds.PatientID = SECRET_ID
    ds.PatientBirthDate = "19700101"
    ds.Modality = "PX"
    ds.StudyDate = "20261201"
    ds.BodyPartExamined = "JAW"
    ds.Manufacturer = "Acme Dental"
    ds.ManufacturerModelName = "Pano 3000"
    shape = pixels.shape
    ds.Rows, ds.Columns = (shape[-3], shape[-2]) if photometric == "RGB" else shape[-2:]
    ds.SamplesPerPixel = 3 if photometric == "RGB" else 1
    ds.PhotometricInterpretation = photometric
    if photometric == "RGB":
        ds.PlanarConfiguration = 0
    ds.BitsAllocated = bits
    ds.BitsStored = bits
    ds.HighBit = bits - 1
    ds.PixelRepresentation = 0
    if frames > 1:
        ds.NumberOfFrames = frames
    for key, value in tags.items():
        setattr(ds, key, value)
    dtype = np.dtype("u1") if bits == 8 else np.dtype("<u2" if little else ">u2")
    ds.PixelData = pixels.astype(dtype).tobytes()
    ds["PixelData"].VR = "OB" if bits == 8 else "OW"
    buf = io.BytesIO()
    ds.save_as(
        buf,
        enforce_file_format=True,
        little_endian=little,
        implicit_vr=syntax == ImplicitVRLittleEndian,
    )
    return buf.getvalue()


def gradient16(rows=64, cols=64) -> np.ndarray:
    """0 .. 4032 left to right: value = column * 64."""
    return np.tile(np.arange(cols, dtype=np.uint16) * 64, (rows, 1))


def gradient8(rows=32, cols=64) -> np.ndarray:
    return np.tile((np.arange(cols) * 255 // (cols - 1)).astype(np.uint8), (rows, 1))


def preview(client, patient_id, doc_id) -> Image.Image:
    response = client.get(f"/api/v1/patients/{patient_id}/xrays/{doc_id}/file/")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    return Image.open(io.BytesIO(b"".join(response.streaming_content)))


def put(client, patient_id, body, name="pano.dcm"):
    return upload(client, patient_id, body, name)


def test_a_16_bit_image_is_windowed_from_its_own_window_tags(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    # centre 2048, width 1024: everything under 1536 is black, over 2560 is white.
    raw = build(gradient16(), WindowCenter=2048, WindowWidth=1024)
    response = put(doctor, pid, raw)
    assert response.status_code == 201, response.json()
    img = preview(doctor, pid, response.json()["id"]).convert("L")
    assert img.mode == "L" and img.size == (64, 64)
    row = [img.getpixel((x, 5)) for x in range(64)]
    assert row[0] == 0 and row[23] == 0  # 1472 < 1536
    assert row[41] == 255 and row[63] == 255  # 2624 > 2560
    assert 100 < row[32] < 155  # 2048 is the middle of the window
    assert row == sorted(row)  # MONOCHROME2: brighter to the right


def test_without_a_window_the_range_the_pixels_use_is_stretched(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    doc = put(doctor, pid, build(gradient16())).json()
    row = [preview(doctor, pid, doc["id"]).getpixel((x, 0)) for x in (0, 63)]
    assert row == [0, 255]


def test_monochrome1_is_inverted(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient8(), photometric="MONOCHROME1", bits=8)
    doc = put(doctor, pid, raw).json()
    img = preview(doctor, pid, doc["id"])
    assert img.getpixel((0, 3)) == 255 and img.getpixel((63, 3)) == 0  # raw 0 shows white


def test_rescale_slope_and_intercept_are_applied_before_the_window(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    # value*2 - 1000 with the window 0..1000: raw 500 is black, raw 1000 and up is white.
    px = np.tile(np.array([500, 750, 1000, 1500], dtype=np.uint16), (4, 1))
    raw = build(px, RescaleSlope=2, RescaleIntercept=-1000, WindowCenter=500, WindowWidth=1000)
    doc = put(doctor, pid, raw).json()
    img = preview(doctor, pid, doc["id"])
    assert [img.getpixel((x, 0)) for x in range(4)] == [0, 128, 255, 255]


@pytest.mark.parametrize(
    "syntax",
    [ImplicitVRLittleEndian, ExplicitVRLittleEndian, ExplicitVRBigEndian],
    ids=["implicit-le", "explicit-le", "explicit-be"],
)
def test_every_uncompressed_byte_order_gives_the_same_picture(make_user, syntax):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient16(), syntax=syntax, WindowCenter=2048, WindowWidth=1024)
    response = put(doctor, pid, raw)
    assert response.status_code == 201, response.json()
    img = preview(doctor, pid, response.json()["id"])
    assert (img.getpixel((0, 0)), img.getpixel((63, 0))) == (0, 255)


def test_an_rgb_image_keeps_its_colours(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    px = np.zeros((8, 8, 3), dtype=np.uint8)
    px[..., 0] = 200
    px[..., 2] = 40
    doc = put(doctor, pid, build(px, photometric="RGB", bits=8)).json()
    img = preview(doctor, pid, doc["id"])
    assert img.mode == "RGB" and img.getpixel((3, 3)) == (200, 0, 40)


def test_a_multi_frame_file_previews_frame_zero_and_says_how_many(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    frame0 = gradient8(16, 16)
    frame1 = 255 - frame0
    px = np.stack([frame0, frame1, frame0])
    response = put(doctor, pid, build(px, bits=8, frames=3))
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["dicom"]["number_of_frames"] == 3
    doc = PatientDocument.objects.get(pk=body["id"])
    assert doc.dicom_meta["number_of_frames"] == 3 and doc.dicom_meta["samples_per_pixel"] == 1
    img = preview(doctor, pid, body["id"])
    assert (img.getpixel((0, 0)), img.getpixel((15, 0))) == (0, 255)  # frame 0, not frame 1


def test_the_original_comes_back_byte_for_byte_under_its_own_name(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient16())
    doc_id = put(doctor, pid, raw, "panorama 2026.dcm").json()["id"]
    response = doctor.get(f"/api/v1/patients/{pid}/xrays/{doc_id}/original/")
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == raw
    assert response["Content-Disposition"].startswith("attachment;")
    assert "panorama 2026.dcm" in response["Content-Disposition"]
    assert response["X-Content-Type-Options"] == "nosniff"


def test_the_list_carries_the_whitelisted_facts_and_never_the_dicom_patient(make_user, caplog):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    with caplog.at_level(logging.DEBUG):
        created = put(doctor, pid, build(gradient16()))
        listing = doctor.get(f"/api/v1/patients/{pid}/xrays/")
    row = listing.json()["results"][0]
    assert row["file_kind"] == "dicom"
    assert row["dicom"] == {
        "modality": "PX",
        "study_date": "2026-12-01",
        "body_part": "JAW",
        "device": "Acme Dental Pano 3000",
        "number_of_frames": 1,
    }
    everything = created.content.decode() + listing.content.decode() + caplog.text
    everything += str(PatientDocument.objects.get().dicom_meta)
    assert SECRET_NAME not in everything and "ZZQX" not in everything
    assert "19700101" not in everything


def test_a_compressed_file_is_refused_with_its_code_and_leaves_nothing(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    before = _stored_files()
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = JPEGBaseline8Bit
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\x00" * 128)
    ds.SOPClassUID = SecondaryCaptureImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Rows = ds.Columns = 8
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = encapsulate([b"\xff\xd8\xff\xe0" + b"\x00" * 30])
    ds["PixelData"] = DataElement(0x7FE00010, "OB", ds.PixelData, is_undefined_length=True)
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    response = put(doctor, pid, buf.getvalue())
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "dicom_compressed_unsupported"
    assert PatientDocument.objects.count() == 0
    assert _stored_files() == before


def test_a_file_that_does_not_parse_leaves_no_row_and_no_file(make_user, caplog):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    before = _stored_files()
    junk = b"\x00" * 128 + b"DICM" + b"\x13\x37" * 200
    with caplog.at_level(logging.DEBUG):
        response = put(doctor, pid, junk)
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "dicom_unreadable"
    assert PatientDocument.objects.count() == 0 and _stored_files() == before
    # the log names the exception type and nothing the file said
    assert "dicom parse failed:" in caplog.text


def test_a_file_without_an_image_is_refused(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient8(), bits=8)
    ds_bytes = _drop_pixel_data(raw)
    response = put(doctor, pid, ds_bytes)
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "dicom_no_pixel_data"


def test_the_pixel_count_is_checked_before_decoding(make_user, monkeypatch):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    monkeypatch.setattr(dicom, "MAX_DICOM_SAMPLES", 100)

    def boom(*a, **k):  # decoding must never be reached
        raise AssertionError("decoded")

    monkeypatch.setattr("pydicom.pixels.pixel_array", boom)
    response = put(doctor, pid, build(gradient16()))
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "dicom_image_too_large"
    assert PatientDocument.objects.count() == 0


def test_a_big_preview_is_capped_on_the_long_side(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    px = np.tile(np.arange(3000, dtype=np.uint16), (60, 1))
    doc = put(doctor, pid, build(px)).json()
    img = preview(doctor, pid, doc["id"])
    assert img.size == (dicom.PREVIEW_MAX_SIDE, 48)


def test_a_dicom_has_its_own_size_limit_and_the_rest_keep_theirs(make_user, monkeypatch):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient16())
    monkeypatch.setattr(clinical, "MAX_DICOM_BYTES", len(raw) - 1)
    too_big = put(doctor, pid, raw)
    assert too_big.status_code == 400
    assert too_big.json()["error"]["code"] == "file_too_large"
    monkeypatch.setattr(clinical, "MAX_DICOM_BYTES", len(raw))
    assert put(doctor, pid, raw).status_code == 201
    # the constants say what the brief says; a JPG is still held to 15 MB
    assert clinical.MAX_DICOM_BYTES != 60 * 1024 * 1024  # patched here
    monkeypatch.undo()
    assert clinical.MAX_DICOM_BYTES == 60 * 1024 * 1024
    assert clinical.MAX_FILE_BYTES == 15 * 1024 * 1024
    assert clinical.MAX_PATIENT_BYTES == 500 * 1024 * 1024
    assert upload(doctor, pid, JPG + b"\x00" * clinical.MAX_FILE_BYTES, "h.jpg").status_code == 400


def test_the_patient_total_counts_the_originals_and_their_previews(make_user, monkeypatch):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient16())
    first = put(doctor, pid, raw)
    assert first.status_code == 201
    doc = PatientDocument.objects.get(pk=first.json()["id"])
    assert doc.preview_bytes == doc.preview_file.size > 0  # the stored preview, not a guess
    one = doc.size_bytes + doc.preview_bytes
    # room for a second original but not for its preview: the old, originals-only sum would pass
    monkeypatch.setattr(clinical, "MAX_PATIENT_BYTES", one + len(raw) + doc.preview_bytes - 1)
    refused = put(doctor, pid, raw)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "patient_storage_full"
    assert PatientDocument.objects.count() == 1
    monkeypatch.setattr(clinical, "MAX_PATIENT_BYTES", 2 * one)
    assert put(doctor, pid, raw).status_code == 201


def test_a_file_that_cannot_fit_is_refused_before_it_is_rendered(make_user, monkeypatch):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    raw = build(gradient16())
    assert put(doctor, pid, raw).status_code == 201
    doc = PatientDocument.objects.get()
    used = doc.size_bytes + doc.preview_bytes
    # no room even for the original on its own: the raw size alone busts the budget
    monkeypatch.setattr(clinical, "MAX_PATIENT_BYTES", used + len(raw) - 1)
    calls = []
    real = dicom.render
    monkeypatch.setattr(dicom, "render", lambda f: calls.append(f) or real(f))
    refused = put(doctor, pid, raw)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "patient_storage_full"
    assert calls == []  # nothing decoded, nothing PNG-encoded
    assert PatientDocument.objects.count() == 1
    # and the exact check still rules once there is room for the original but not its preview
    monkeypatch.setattr(clinical, "MAX_PATIENT_BYTES", used + len(raw) + doc.preview_bytes - 1)
    assert put(doctor, pid, raw).json()["error"]["code"] == "patient_storage_full"
    assert calls != []  # this one did render, and the post-render check is what refused it


def test_a_colour_model_the_app_cannot_show_is_refused_with_its_code(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    before = _stored_files()
    raw = build(gradient8(), bits=8, photometric="PALETTE COLOR")
    response = put(doctor, pid, raw)
    assert response.status_code == 400, response.json()
    assert response.json()["error"]["code"] == "dicom_unsupported_photometric"
    assert PatientDocument.objects.count() == 0 and _stored_files() == before


def test_permission_and_branch_scope_cover_the_preview_and_the_original(make_user):
    doctor = client_for(make_user, "doctor", ("MI",))
    pid = make_patient(doctor)
    reception = client_for(make_user, "reception", ("MI",))
    raw = build(gradient16())
    assert put(reception, pid, raw).status_code == 403  # writes need patients.medical
    doc_id = put(doctor, pid, raw).json()["id"]
    base = f"/api/v1/patients/{pid}/xrays/{doc_id}"
    assert reception.get(f"{base}/file/").status_code == 200  # reads need only the file
    assert reception.get(f"{base}/original/").status_code == 200
    other = client_for(make_user, "doctor", ("SM",))
    assert other.get(f"{base}/file/").status_code == 404
    assert other.get(f"{base}/original/").status_code == 404
    anon = type(doctor)()
    assert anon.get(f"{base}/original/").status_code in (401, 403)


def test_a_jpg_and_a_dicom_sit_side_by_side_in_the_list(make_user):
    doctor = client_for(make_user, "doctor")
    pid = make_patient(doctor)
    assert upload(doctor, pid, JPG, "bitewing.jpg").status_code == 201
    assert put(doctor, pid, build(gradient16())).status_code == 201
    kinds = sorted(
        r["file_kind"] for r in doctor.get(f"/api/v1/patients/{pid}/xrays/").json()["results"]
    )
    assert kinds == ["dicom", "image"]


def _stored_files() -> set[str]:
    root = Path(settings.MEDIA_ROOT)
    return {str(p) for p in root.rglob("*") if p.is_file()} if root.exists() else set()


def _drop_pixel_data(raw: bytes) -> bytes:
    import pydicom

    ds = pydicom.dcmread(io.BytesIO(raw))
    del ds.PixelData
    out = io.BytesIO()
    ds.save_as(out, enforce_file_format=True)
    return out.getvalue()


_ = (Dataset, SimpleUploadedFile)
