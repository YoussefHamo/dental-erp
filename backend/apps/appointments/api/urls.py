from django.urls import path

from .views import (
    AppointmentDetailView,
    AppointmentListCreateView,
    AppointmentStatusView,
    BranchClinicDetailView,
    BranchClinicsView,
    BranchDoctorScheduleView,
    BranchHoursView,
    BranchSettingsView,
    DayScheduleView,
    WaitlistCreateView,
    WaitlistDeleteView,
    WaitlistPromoteView,
)

urlpatterns = [
    path("appointments/day/", DayScheduleView.as_view(), name="appointments-day"),
    path("appointments/", AppointmentListCreateView.as_view(), name="appointments-create"),
    path(
        "appointments/<int:appointment_id>/",
        AppointmentDetailView.as_view(),
        name="appointments-detail",
    ),
    path(
        "appointments/<int:appointment_id>/status/",
        AppointmentStatusView.as_view(),
        name="appointments-status",
    ),
    path("waitlist/", WaitlistCreateView.as_view(), name="waitlist-create"),
    path("waitlist/<int:entry_id>/", WaitlistDeleteView.as_view(), name="waitlist-delete"),
    path(
        "waitlist/<int:entry_id>/promote/",
        WaitlistPromoteView.as_view(),
        name="waitlist-promote",
    ),
    path(
        "branches/<int:branch_id>/schedule-settings/",
        BranchSettingsView.as_view(),
        name="branch-schedule-settings",
    ),
    path(
        "branches/<int:branch_id>/hours/",
        BranchHoursView.as_view(),
        name="branch-hours",
    ),
    path(
        "branches/<int:branch_id>/clinics/",
        BranchClinicsView.as_view(),
        name="branch-clinics",
    ),
    path(
        "branches/<int:branch_id>/clinics/<int:clinic_id>/",
        BranchClinicDetailView.as_view(),
        name="branch-clinic-detail",
    ),
    path(
        "branches/<int:branch_id>/doctor-schedules/",
        BranchDoctorScheduleView.as_view(),
        name="branch-doctor-schedules",
    ),
]
