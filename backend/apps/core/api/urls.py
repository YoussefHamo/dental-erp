from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.core.api import audit_views, branch_views, views
from apps.core.api.views import AuthRateThrottle


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [AuthRateThrottle]


urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("auth/csrf/", views.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login/", views.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", views.MeView.as_view(), name="auth-me"),
    path("auth/token/", views.TokenView.as_view(), name="auth-token"),
    path("auth/token/refresh/", ThrottledTokenRefreshView.as_view(), name="auth-token-refresh"),
    path("branches/", branch_views.BranchListCreateView.as_view(), name="branch-list"),
    path("branches/<int:pk>/", branch_views.BranchDetailView.as_view(), name="branch-detail"),
    path("audit-logs/", audit_views.AuditLogListView.as_view(), name="audit-log-list"),
]
