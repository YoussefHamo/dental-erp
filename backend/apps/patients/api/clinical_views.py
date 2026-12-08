"""The medical file's clinical documents: x-rays, prescriptions, consents and the patient audit.

Reads need the patient-file permission (`patients.read`); every write needs `patients.medical`,
the same permission that already guards the medical history, so no new permission was invented.
"""

from __future__ import annotations

from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.core.api.base import DefaultPagination, StrictSerializer
from apps.core.api.exception_handler import client_ip
from apps.core.api.serializers import AuditLogOutSerializer
from apps.core.permissions import RolePermission
from apps.core.permissions_registry import P
from apps.patients import selectors
from apps.patients.models import DocumentKind
from apps.patients.services import clinical
from apps.patients.services import patients as service


def document_out(doc) -> dict:
    return {
        "id": doc.pk,
        "name": doc.original_name,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "taken_on": doc.taken_on.isoformat() if doc.taken_on else None,
        "note": doc.note,
        "uploaded_by": doc.created_by.full_name if doc.created_by else "",
        "uploaded_at": doc.created_at.isoformat(),
        # What the document is, and separately what the file is: a transfer letter can be a PDF.
        "kind": doc.kind,
        "file_kind": "dicom" if doc.is_dicom else ("pdf" if doc.ext == "pdf" else "image"),
        # Only the whitelisted facts (services/dicom.py): never the DICOM patient name.
        "dicom": (
            {
                "modality": doc.dicom_meta.get("modality", ""),
                "study_date": doc.dicom_meta.get("study_date", ""),
                "body_part": doc.dicom_meta.get("body_part", ""),
                "device": doc.dicom_meta.get("device", ""),
                "number_of_frames": doc.dicom_meta.get("number_of_frames", 1),
            }
            if doc.is_dicom
            else None
        ),
    }


def drug_out(drug) -> dict:
    return {
        "name": drug.name,
        "dose": drug.dose,
        "frequency": drug.frequency,
        "duration": drug.duration,
        "instructions": drug.instructions,
    }


def prescription_out(prescription) -> dict:
    return {
        "id": prescription.pk,
        "patient": prescription.patient_id,
        "patient_name": prescription.patient.full_name,
        "file_number": prescription.patient.file_number,
        "issued_on": prescription.issued_on.isoformat(),
        "doctor": prescription.doctor.full_name,
        "notes": prescription.notes,
        "drugs": [drug_out(d) for d in prescription.drugs.all()],
    }


def consent_out(consent) -> dict:
    return {
        "id": consent.pk,
        "patient": consent.patient_id,
        # Whose consent it is: a signed sheet with no name on it proves nothing (Main, 5 Dec).
        "patient_name": consent.patient.full_name,
        "file_number": consent.patient.file_number,
        "procedure": consent.procedure,
        "text_agreed": consent.text_agreed,
        "signed_on": consent.signed_on.isoformat(),
        "taken_by": consent.taken_by.full_name,
        "version": consent.version,
        "supersedes": consent.supersedes_id,
        # The print view shows the stored signature; the bytes come from the authenticated view.
        "signature_url": (
            f"/api/v1/patients/{consent.patient_id}/consents/{consent.pk}/signature/"
        ),
    }


class DocumentUploadSerializer(StrictSerializer):
    # allow_empty_file so the service, not the serializer, decides and can answer with a code.
    file = serializers.FileField(allow_empty_file=True)
    taken_on = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    # The tab that uploads today is the x-ray tab, so a file that names no kind is an image of one.
    kind = serializers.ChoiceField(
        choices=DocumentKind.choices, required=False, default=DocumentKind.IMAGING
    )


class DocumentDeleteSerializer(StrictSerializer):
    # Blank allowed here: the service answers with delete_reason_required, a real code.
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class DrugSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    dose = serializers.CharField(max_length=80, required=False, allow_blank=True)
    frequency = serializers.CharField(max_length=80, required=False, allow_blank=True)
    duration = serializers.CharField(max_length=80, required=False, allow_blank=True)
    instructions = serializers.CharField(max_length=200, required=False, allow_blank=True)


class PrescriptionCreateSerializer(StrictSerializer):
    issued_on = serializers.DateField()
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    drugs = DrugSerializer(many=True)


class ConsentCreateSerializer(StrictSerializer):
    procedure = serializers.CharField(max_length=160, required=False, allow_blank=True)
    text_agreed = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    signed_on = serializers.DateField()
    signature = serializers.FileField(allow_empty_file=True)


class PatientScopedView(GenericAPIView):
    """One patient's medical file. The patient is fetched through the same branch-scoped read the
    patient screen uses, so another branch's patient is a 404 here too."""

    permission_classes = [RolePermission]

    def patient(self, request, pk: int):
        return service.get_patient_for_user(request.user, pk)


class XrayListCreateView(PatientScopedView):
    parser_classes = [MultiPartParser, FormParser]
    permission_map = {"GET": P.PATIENTS_READ, "POST": P.PATIENTS_MEDICAL}
    pagination_class = DefaultPagination
    serializer_class = DocumentUploadSerializer

    def get(self, request, pk):
        patient = self.patient(request, pk)
        rows = selectors.documents_for_user(request.user).filter(patient=patient)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response([document_out(d) for d in page])

    def post(self, request, pk):
        patient = self.patient(request, pk)
        data = DocumentUploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        doc = clinical.add_document(
            user=request.user,
            patient=patient,
            upload=data.validated_data["file"],
            taken_on=data.validated_data.get("taken_on"),
            note=data.validated_data.get("note", ""),
            kind=data.validated_data.get("kind", DocumentKind.IMAGING),
            ip=client_ip(request),
        )
        return Response(document_out(doc), status=201)


class XrayDeleteView(PatientScopedView):
    permission_map = {"POST": P.PATIENTS_MEDICAL}
    serializer_class = DocumentDeleteSerializer

    def post(self, request, pk, doc_id):
        patient = self.patient(request, pk)
        doc = selectors.documents_for_user(request.user).filter(patient=patient, pk=doc_id).first()
        if doc is None:
            from apps.core.errors import NotFoundInBranch

            raise NotFoundInBranch("Not found.")
        data = DocumentDeleteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        clinical.delete_document(
            user=request.user,
            document=doc,
            reason=data.validated_data.get("reason", ""),
            ip=client_ip(request),
        )
        return Response({"deleted": True})


class XrayFileView(PatientScopedView):
    """The bytes. Authenticated, permission-checked and branch-scoped; never a static URL."""

    permission_map = {"GET": P.PATIENTS_READ}

    def get(self, request, pk, doc_id):
        from django.http import FileResponse

        patient = self.patient(request, pk)
        doc = selectors.documents_for_user(request.user).filter(patient=patient, pk=doc_id).first()
        if doc is None:
            from apps.core.errors import NotFoundInBranch

            raise NotFoundInBranch("Not found.")
        if doc.is_dicom:  # the tab shows the rendered preview; the original has its own endpoint
            response = FileResponse(doc.preview_file.open("rb"), content_type="image/png")
            response["Content-Disposition"] = f'inline; filename="{doc.pk}.png"'
        else:
            response = FileResponse(doc.file.open("rb"), content_type=doc.mime_type)
            response["Content-Disposition"] = f'inline; filename="{doc.pk}.{doc.ext}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


class XrayOriginalView(PatientScopedView):
    """The untouched original, as an attachment under its own filename. Same permission and
    branch scope as the preview."""

    permission_map = {"GET": P.PATIENTS_READ}

    def get(self, request, pk, doc_id):
        from django.http import FileResponse

        patient = self.patient(request, pk)
        doc = selectors.documents_for_user(request.user).filter(patient=patient, pk=doc_id).first()
        if doc is None:
            from apps.core.errors import NotFoundInBranch

            raise NotFoundInBranch("Not found.")
        name = "".join(
            c for c in doc.original_name.replace("\\", "/").split("/")[-1] if c.isprintable()
        )
        response = FileResponse(
            doc.file.open("rb"),
            as_attachment=True,
            filename=name or f"{doc.pk}.{doc.ext}",
            content_type="application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PrescriptionListCreateView(PatientScopedView):
    permission_map = {"GET": P.PATIENTS_READ, "POST": P.PATIENTS_MEDICAL}
    pagination_class = DefaultPagination
    serializer_class = PrescriptionCreateSerializer

    def get(self, request, pk):
        patient = self.patient(request, pk)
        rows = selectors.prescriptions_for_user(request.user).filter(patient=patient)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response([prescription_out(p) for p in page])

    def post(self, request, pk):
        patient = self.patient(request, pk)
        data = PrescriptionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        prescription = clinical.add_prescription(
            user=request.user,
            patient=patient,
            issued_on=data.validated_data["issued_on"],
            drugs=[dict(d) for d in data.validated_data["drugs"]],
            notes=data.validated_data.get("notes", ""),
            ip=client_ip(request),
        )
        prescription.refresh_from_db()
        return Response(prescription_out(prescription), status=201)


class ConsentListCreateView(PatientScopedView):
    parser_classes = [MultiPartParser, FormParser]
    permission_map = {"GET": P.PATIENTS_READ, "POST": P.PATIENTS_MEDICAL}
    pagination_class = DefaultPagination
    serializer_class = ConsentCreateSerializer

    def get(self, request, pk):
        patient = self.patient(request, pk)
        rows = selectors.consents_for_user(request.user).filter(patient=patient)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response([consent_out(c) for c in page])

    def post(self, request, pk):
        patient = self.patient(request, pk)
        data = ConsentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        consent = clinical.add_consent(
            user=request.user,
            patient=patient,
            procedure=data.validated_data["procedure"],
            text_agreed=data.validated_data["text_agreed"],
            signed_on=data.validated_data["signed_on"],
            signature=data.validated_data["signature"],
            ip=client_ip(request),
        )
        return Response(consent_out(consent), status=201)


class ConsentSignatureView(PatientScopedView):
    """The signature image on a signed consent. Authenticated and branch-scoped, like the x-ray."""

    permission_map = {"GET": P.PATIENTS_READ}

    def get(self, request, pk, consent_id):
        from django.http import FileResponse

        from apps.core.errors import NotFoundInBranch

        patient = self.patient(request, pk)
        consent = (
            selectors.consents_for_user(request.user).filter(patient=patient, pk=consent_id).first()
        )
        if consent is None or not consent.signature:
            raise NotFoundInBranch("Not found.")
        response = FileResponse(consent.signature.open("rb"), content_type=consent.signature_mime)
        response["Content-Disposition"] = f'inline; filename="{consent.pk}.{consent.signature_ext}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PatientAuditView(PatientScopedView):
    """The patient's own audit trail, read from the one audit store (core.AuditLog)."""

    permission_map = {"GET": P.PATIENTS_READ}
    pagination_class = DefaultPagination
    serializer_class = AuditLogOutSerializer

    def get(self, request, pk):
        patient = self.patient(request, pk)
        rows = selectors.patient_audit(request.user, patient)
        page = self.paginate_queryset(rows)
        serializer = AuditLogOutSerializer(page, many=True, context={"request": request})
        return self.get_paginated_response(serializer.data)
