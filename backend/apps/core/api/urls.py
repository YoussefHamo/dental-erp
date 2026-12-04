from django.urls import path

from apps.core.api import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
]
