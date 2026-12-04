from django.urls import path

from apps.billing.api import views

urlpatterns = [
    path("billing/procedures/", views.CatalogueView.as_view(), name="billing-catalogue"),
    path(
        "billing/procedures/new/", views.ProcedureCreateView.as_view(), name="billing-procedure-new"
    ),
    path("billing/prices/", views.PriceCreateView.as_view(), name="billing-price-new"),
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
    path("payments/<int:pk>/refund/", views.PaymentRefundView.as_view(), name="payment-refund"),
    path("shifts/", views.ShiftListCreateView.as_view(), name="shift-list"),
    path("shifts/current/", views.ShiftCurrentView.as_view(), name="shift-current"),
    path("shifts/<int:pk>/", views.ShiftDetailView.as_view(), name="shift-detail"),
    path("shifts/<int:pk>/close/", views.ShiftCloseView.as_view(), name="shift-close"),
    path("shifts/<int:pk>/review/", views.ShiftReviewView.as_view(), name="shift-review"),
    path("patients/<int:pk>/balance/", views.PatientBalanceView.as_view(), name="patient-balance"),
]
