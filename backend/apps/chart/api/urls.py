from django.urls import path

from apps.chart.api import views

urlpatterns = [
    path("patients/<int:pk>/chart/", views.PatientChartView.as_view(), name="patient-chart"),
    path(
        "patients/<int:pk>/chart/entries/",
        views.ChartEntryCreateView.as_view(),
        name="patient-chart-entry",
    ),
    path("chart/entries/<int:pk>/", views.ChartEntryStatusView.as_view(), name="chart-entry"),
    path("patients/<int:pk>/plans/", views.PlanListCreateView.as_view(), name="patient-plans"),
    path("plans/<int:pk>/accept/", views.PlanAcceptView.as_view(), name="plan-accept"),
    path(
        "patients/<int:pk>/chart/tooth/",
        views.ToothConditionView.as_view(),
        name="patient-chart-tooth",
    ),
]
