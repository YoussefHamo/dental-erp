from django.urls import path

from apps.appointments.api import views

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
    path("waitlist/", views.WaitlistCreateView.as_view(), name="waitlist-create"),
    path("waitlist/<int:pk>/", views.WaitlistDetailView.as_view(), name="waitlist-detail"),
    path(
        "waitlist/<int:pk>/promote/", views.WaitlistPromoteView.as_view(), name="waitlist-promote"
    ),
]
