from django.urls import path

from apps.appointments.api import settings_views, views

urlpatterns = [
    path("schedule/", views.ScheduleView.as_view(), name="schedule-day"),
    path(
        "patients/<int:pk>/appointments/",
        views.PatientAppointmentsView.as_view(),
        name="patient-appointments",
    ),
    path("appointments/", views.AppointmentCreateView.as_view(), name="appointment-create"),
    path(
        "appointments/<int:pk>/", views.AppointmentDetailView.as_view(), name="appointment-detail"
    ),
    path(
        "appointments/<int:pk>/status/",
        views.AppointmentStatusView.as_view(),
        name="appointment-status",
    ),
    path(
        "appointments/<int:pk>/postpone/",
        views.AppointmentPostponeView.as_view(),
        name="appointment-postpone",
    ),
    path("statuses/", settings_views.StatusListView.as_view(), name="status-list"),
    path(
        "settings/branches/<int:branch_id>/",
        settings_views.BranchScheduleView.as_view(),
        name="branch-schedule",
    ),
    path(
        "settings/branches/<int:branch_id>/doctors/",
        settings_views.BranchDoctorsView.as_view(),
        name="branch-doctors",
    ),
    path(
        "settings/branches/<int:branch_id>/hours/",
        settings_views.BranchHoursView.as_view(),
        name="branch-hours",
    ),
    path(
        "settings/branches/<int:branch_id>/appointments/",
        settings_views.BranchSettingsView.as_view(),
        name="branch-appointment-settings",
    ),
    path(
        "settings/branches/<int:branch_id>/doctors/<int:doctor_id>/",
        settings_views.DoctorWeekView.as_view(),
        name="doctor-week",
    ),
    path(
        "settings/branches/<int:branch_id>/doctors/<int:doctor_id>/exceptions/",
        settings_views.DoctorExceptionView.as_view(),
        name="doctor-exception-create",
    ),
    path(
        "settings/exceptions/<int:pk>/",
        settings_views.DoctorExceptionDetailView.as_view(),
        name="doctor-exception-detail",
    ),
    path("waitlist/", views.WaitlistCreateView.as_view(), name="waitlist-create"),
    path("waitlist/<int:pk>/", views.WaitlistDetailView.as_view(), name="waitlist-detail"),
    path(
        "waitlist/<int:pk>/promote/", views.WaitlistPromoteView.as_view(), name="waitlist-promote"
    ),
]
