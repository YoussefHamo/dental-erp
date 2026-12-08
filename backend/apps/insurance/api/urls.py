from django.urls import path

from apps.insurance.api import views

urlpatterns = [
    path("companies/", views.CompanyListCreateView.as_view(), name="company-list"),
    path("companies/<int:pk>/", views.CompanyDetailView.as_view(), name="company-detail"),
    path("companies/<int:pk>/prices/", views.CompanyPricesView.as_view(), name="company-prices"),
    path(
        "companies/<int:pk>/coverage/",
        views.CompanyCoverageView.as_view(),
        name="company-coverage",
    ),
    path(
        "chart/entries/<int:pk>/approval/",
        views.EntryApprovalView.as_view(),
        name="entry-approval",
    ),
    path("approvals/", views.ApprovalListView.as_view(), name="approval-list"),
    path("claims/", views.ClaimBatchListCreateView.as_view(), name="claim-batch-list"),
    path("claims/<int:pk>/", views.ClaimBatchDetailView.as_view(), name="claim-batch-detail"),
    path(
        "claims/<int:pk>/submit/",
        views.ClaimBatchSubmitView.as_view(),
        name="claim-batch-submit",
    ),
    path(
        "claims/<int:pk>/settle/",
        views.ClaimBatchSettleView.as_view(),
        name="claim-batch-settle",
    ),
    path(
        "claims/lines/<int:pk>/settle/",
        views.ClaimLineSettleView.as_view(),
        name="claim-line-settle",
    ),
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
