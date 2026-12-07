from django.urls import path

from apps.chart.api import views

urlpatterns = [
    path("patients/<int:pk>/chart/", views.PatientChartView.as_view(), name="patient-chart"),
    path(
        "patients/<int:pk>/chart/prior-approval/",
        views.PriorApprovalView.as_view(),
        name="patient-chart-prior-approval",
    ),
    path(
        "patients/<int:pk>/chart/entries/",
        views.ChartEntryCreateView.as_view(),
        name="patient-chart-entry",
    ),
    path("chart/entries/<int:pk>/", views.ChartEntryStatusView.as_view(), name="chart-entry"),
    path(
        "chart/entries/<int:pk>/undo/",
        views.EntryUndoView.as_view(),
        name="chart-entry-undo",
    ),
    path("chart/undo-requests/", views.UndoRequestListView.as_view(), name="undo-list"),
    path(
        "chart/undo-requests/<int:pk>/decide/",
        views.UndoDecideView.as_view(),
        name="undo-decide",
    ),
    path(
        "chart/undo-requests/<int:pk>/cancel/",
        views.UndoCancelView.as_view(),
        name="undo-cancel",
    ),
    path("patients/<int:pk>/plans/", views.PlanListCreateView.as_view(), name="patient-plans"),
    path("plans/<int:pk>/accept/", views.PlanAcceptView.as_view(), name="plan-accept"),
    path(
        "patients/<int:pk>/chart/tooth/",
        views.ToothConditionView.as_view(),
        name="patient-chart-tooth",
    ),
    path("chart/procedure-types/", views.ProcedureTypeListView.as_view(), name="chart-types"),
    path(
        "chart/procedure-types/<int:pk>/",
        views.ProcedureTypeUpdateView.as_view(),
        name="chart-type",
    ),
]
