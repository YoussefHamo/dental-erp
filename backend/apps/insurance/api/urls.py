from django.urls import path

from apps.insurance.api import views

urlpatterns = [
    path("companies/", views.CompanyListCreateView.as_view(), name="company-list"),
    path("companies/<int:pk>/", views.CompanyDetailView.as_view(), name="company-detail"),
    path("companies/<int:pk>/prices/", views.CompanyPricesView.as_view(), name="company-prices"),
    path(
        "chart/entries/<int:pk>/approval/",
        views.EntryApprovalView.as_view(),
        name="entry-approval",
    ),
    path("approvals/", views.ApprovalListView.as_view(), name="approval-list"),
    path(
        "approvals/<int:pk>/cancel/",
        views.ApprovalCancelView.as_view(),
        name="approval-cancel",
    ),
    path(
        "approvals/<int:pk>/decide/",
        views.ApprovalDecisionView.as_view(),
        name="approval-decide",
    ),
]
