from django.urls import path

from apps.billing.api import views

urlpatterns = [
    path("billing/procedures/", views.CatalogueView.as_view(), name="billing-catalogue"),
    path(
        "billing/procedures/new/", views.ProcedureCreateView.as_view(), name="billing-procedure-new"
    ),
    path("billing/prices/", views.PriceCreateView.as_view(), name="billing-price-new"),
    path("billing/grades/", views.GradeListView.as_view(), name="billing-grades"),
    path("invoices/", views.InvoiceListCreateView.as_view(), name="invoice-list"),
    path("invoices/<int:pk>/", views.InvoiceDetailView.as_view(), name="invoice-detail"),
    path("invoices/<int:pk>/issue/", views.InvoiceIssueView.as_view(), name="invoice-issue"),
    path("invoices/<int:pk>/void/", views.InvoiceVoidView.as_view(), name="invoice-void"),
    path("invoices/<int:pk>/payments/", views.InvoicePaymentView.as_view(), name="invoice-pay"),
    path(
        "invoices/<int:pk>/installments/",
        views.InvoiceInstallmentsView.as_view(),
        name="invoice-plan",
    ),
    path("invoices/<int:pk>/receipt/", views.ReceiptView.as_view(), name="invoice-receipt"),
    path("invoices/<int:pk>/bill/", views.InvoiceBillView.as_view(), name="invoice-bill"),
    path("refund-requests/", views.RefundRequestListView.as_view(), name="refund-request-list"),
    path(
        "refund-requests/new/",
        views.RefundRequestCreateView.as_view(),
        name="refund-request-new",
    ),
    path(
        "refund-requests/<int:pk>/decide/",
        views.RefundDecideView.as_view(),
        name="refund-request-decide",
    ),
    path(
        "refund-requests/<int:pk>/pay/",
        views.RefundExecuteView.as_view(),
        name="refund-request-pay",
    ),
    path(
        "refund-requests/<int:pk>/cancel/",
        views.RefundCancelView.as_view(),
        name="refund-request-cancel",
    ),
    path(
        "refund-requests/<int:pk>/voucher/",
        views.RefundVoucherView.as_view(),
        name="refund-request-voucher",
    ),
    path("shifts/", views.ShiftListCreateView.as_view(), name="shift-list"),
    path("shifts/current/", views.ShiftCurrentView.as_view(), name="shift-current"),
    path("shifts/<int:pk>/", views.ShiftDetailView.as_view(), name="shift-detail"),
    path("shifts/<int:pk>/close/", views.ShiftCloseView.as_view(), name="shift-close"),
    path("shifts/<int:pk>/review/", views.ShiftReviewView.as_view(), name="shift-review"),
    path(
        "invoices/from-completed/",
        views.InvoiceFromCompletedView.as_view(),
        name="invoice-from-completed",
    ),
    path("advances/", views.AdvanceListCreateView.as_view(), name="advance-list"),
    path("patients/<int:pk>/balance/", views.PatientBalanceView.as_view(), name="patient-balance"),
    path(
        "patients/<int:pk>/statement/",
        views.PatientStatementView.as_view(),
        name="patient-statement",
    ),
    path(
        "patients/<int:pk>/billable/",
        views.PatientBillableView.as_view(),
        name="patient-billable",
    ),
]
