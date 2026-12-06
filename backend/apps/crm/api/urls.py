from django.urls import path

from apps.crm.api import views

urlpatterns = [
    path("crm/today/", views.CrmTodayView.as_view(), name="crm-today"),
    path("crm/contacts/", views.ContactListView.as_view(), name="crm-contacts"),
    path("crm/complaints/", views.ComplaintListView.as_view(), name="crm-complaints"),
    path(
        "crm/complaints/<int:pk>/handle/",
        views.ComplaintHandleView.as_view(),
        name="crm-complaint-handle",
    ),
    path(
        "crm/complaints/<int:pk>/close/",
        views.ComplaintCloseView.as_view(),
        name="crm-complaint-close",
    ),
]
