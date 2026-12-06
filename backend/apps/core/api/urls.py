from django.urls import path

from apps.core.api import audit_views, branch_views, live_views, role_views, staff_views, views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("auth/csrf/", views.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login/", views.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", views.MeView.as_view(), name="auth-me"),
    path("auth/password/", views.PasswordChangeView.as_view(), name="auth-password"),
    path("auth/token/", views.TokenView.as_view(), name="auth-token"),
    path("auth/token/refresh/", views.TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/token/logout/", views.TokenLogoutView.as_view(), name="auth-token-logout"),
    path("branches/", branch_views.BranchListCreateView.as_view(), name="branch-list"),
    path("branches/<int:pk>/", branch_views.BranchDetailView.as_view(), name="branch-detail"),
    path("audit-logs/", audit_views.AuditLogListView.as_view(), name="audit-log-list"),
    path("staff/", staff_views.StaffListView.as_view(), name="staff-list"),
    path(
        "staff/role-options/",
        staff_views.StaffRoleOptionsView.as_view(),
        name="staff-role-options",
    ),
    path("staff/<int:pk>/", staff_views.StaffDetailView.as_view(), name="staff-detail"),
    path(
        "staff/<int:pk>/permissions/",
        staff_views.StaffPermissionView.as_view(),
        name="staff-permissions",
    ),
    path(
        "staff/<int:pk>/password/",
        staff_views.StaffPasswordResetView.as_view(),
        name="staff-password-reset",
    ),
    path("roles/", role_views.RoleListCreateView.as_view(), name="role-list"),
    path("roles/<int:pk>/", role_views.RoleDetailView.as_view(), name="role-detail"),
    path(
        "permissions/",
        role_views.PermissionCatalogueView.as_view(),
        name="permission-catalogue",
    ),
    path("live/", live_views.LiveView.as_view(), name="live"),
    path("notifications/", views.NotificationListView.as_view(), name="notification-list"),
    path(
        "notifications/read-all/",
        views.NotificationReadAllView.as_view(),
        name="notification-read-all",
    ),
    path(
        "notifications/<int:pk>/read/",
        views.NotificationReadView.as_view(),
        name="notification-read",
    ),
]
