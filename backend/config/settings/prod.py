from .base import *  # noqa: F403
from .base import env, env_list

DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "")
if not ALLOWED_HOSTS:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set in production")

# Refuse to boot with a short or placeholder key (SECURITY.md s10).
_PLACEHOLDER_MARKERS = ("change-me", "changeme", "insecure", "test-only", "secret", "example")
if len(SECRET_KEY) < 50 or any(m in SECRET_KEY.lower() for m in _PLACEHOLDER_MARKERS):  # noqa: F405
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be 50+ random characters, not a placeholder")

# HTTPS is terminated by the reverse proxy; TLS_ENABLED=0 only for a plain-HTTP local compose run.
if env("TLS_ENABLED", "1") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Container and uptime health checks speak plain HTTP to the pod; the endpoint returns no data.
    SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
