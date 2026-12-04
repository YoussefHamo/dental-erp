from django.urls import path

from apps.insurance.api import views

urlpatterns = [
    path("companies/", views.CompanyListCreateView.as_view(), name="company-list"),
    path("companies/<int:pk>/", views.CompanyDetailView.as_view(), name="company-detail"),
    path("companies/<int:pk>/prices/", views.CompanyPricesView.as_view(), name="company-prices"),
]
