from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("apps.core.api.urls")),
    path("api/v1/", include("apps.home.api.urls")),
    path("api/v1/", include("apps.reports.api.urls")),
    path("api/v1/", include("apps.patients.api.urls")),
    path("api/v1/", include("apps.appointments.api.urls")),
    path("api/v1/", include("apps.billing.api.urls")),
    path("api/v1/", include("apps.insurance.api.urls")),
    path("api/v1/", include("apps.chart.api.urls")),
    path("api/v1/", include("apps.crm.api.urls")),
]
