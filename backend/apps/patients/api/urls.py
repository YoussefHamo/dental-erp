from django.urls import path

from apps.patients.api import clinical_views as clinical
from apps.patients.api import views

urlpatterns = [
    path("patients/", views.PatientListCreateView.as_view(), name="patient-list"),
    path("patients/<int:pk>/", views.PatientDetailView.as_view(), name="patient-detail"),
    # The medical file's clinical documents (spec 04: الأشعة، الروشتات، الإقرار الموقّع).
    path("patients/<int:pk>/xrays/", clinical.XrayListCreateView.as_view(), name="patient-xrays"),
    path(
        "patients/<int:pk>/xrays/<int:doc_id>/file/",
        clinical.XrayFileView.as_view(),
        name="patient-xray-file",
    ),
    path(
        "patients/<int:pk>/xrays/<int:doc_id>/original/",
        clinical.XrayOriginalView.as_view(),
        name="patient-xray-original",
    ),
    path(
        "patients/<int:pk>/xrays/<int:doc_id>/delete/",
        clinical.XrayDeleteView.as_view(),
        name="patient-xray-delete",
    ),
    path(
        "patients/<int:pk>/prescriptions/",
        clinical.PrescriptionListCreateView.as_view(),
        name="patient-prescriptions",
    ),
    path(
        "patients/<int:pk>/consents/",
        clinical.ConsentListCreateView.as_view(),
        name="patient-consents",
    ),
    path(
        "patients/<int:pk>/consents/<int:consent_id>/signature/",
        clinical.ConsentSignatureView.as_view(),
        name="patient-consent-signature",
    ),
    path("patients/<int:pk>/audit/", clinical.PatientAuditView.as_view(), name="patient-audit"),
]
