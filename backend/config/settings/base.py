"""Shared settings. Every secret comes from the environment (docs/SECURITY.md s10)."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if value is None or (required and value == ""):
        raise ImproperlyConfigured(f"Missing required environment variable {name}")
    return value


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


def database_from_url(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL must be a postgres:// URL")
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": parsed.path.lstrip("/"),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
        "CONN_MAX_AGE": 60,
    }


SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "apps.core",
    "apps.patients",
    "apps.appointments",
    "apps.crm",
    "apps.billing",
    "apps.insurance",
    "apps.chart",
    "apps.home",
    "apps.reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.TraceIdMiddleware",
    # Before anything reads a record: a shared reception PC must not answer from its own cache.
    "apps.core.middleware.ApiNoStoreMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.AbsoluteSessionTimeoutMiddleware",
    "apps.core.middleware.MustChangePasswordMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": database_from_url(env("DATABASE_URL", required=True))}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "core.User"

# Patient files (x-rays, consent signatures) live outside the web root and are read only through
# the authenticated endpoint that checks the patient-file permission (SECURITY.md s6). There is
# deliberately no MEDIA_URL: nothing serves this directory as static.
MEDIA_ROOT = env("MEDIA_ROOT", str(BASE_DIR / "var" / "media"))

LANGUAGE_CODE = "ar"
TIME_ZONE = "UTC"  # storage is UTC; Africa/Cairo is a display concern (BACKEND_STANDARDS s9)
USE_I18N = True
USE_TZ = True

# --- Passwords: Argon2id, 10 chars minimum (SECURITY.md s2) ----------------------------------
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Sessions: 12h idle (sliding), 7 day absolute (middleware), HttpOnly, Lax ----------------
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 60 * 12
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_ABSOLUTE_AGE_SECONDS = 60 * 60 * 24 * 7
CSRF_COOKIE_SAMESITE = "Lax"
# The SPA reads the CSRF cookie to send the header, so it cannot be HttpOnly.
CSRF_COOKIE_HTTPONLY = False

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# --- Shared cache (throttles, IP failure budget) ---------------------------------------------
# Throttle counters must be shared by every gunicorn worker and container, so the default is the
# database cache (table made by `createcachetable`). A Redis cache can replace it by env later.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

# --- Login lockout (SECURITY.md s3) ----------------------------------------------------------
LOGIN_MAX_FAILED_ATTEMPTS = 5
LOGIN_LOCKOUT_MINUTES = 15
LOGIN_MAX_FAILURES_PER_IP_PER_HOUR = 20

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "EXCEPTION_HANDLER": "apps.core.api.exception_handler.api_exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.core.throttling.AnonThrottle",
        "apps.core.throttling.UserThrottle",
    ],
    # live: one check per open screen every five seconds. A person with four tabs open on the
    # day view, the bell and a chart asks about 48 a minute, so the ceiling is well above that.
    # search: one request per pause of 250 ms while typing, so up to four a second for a fast
    # typist - 240 a minute a tab. Fifteen a second covers three counters typing flat out at the
    # same moment (reviewer, 6 Dec: 600 fitted two tabs, and three is Youssef's shape), and is
    # still a real ceiling for a client gone wrong. Every other endpoint keeps its hundred.
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/min",
        "user": "100/min",
        # sign-in: a branch opens at nine and thirty people sign in at once, from one address
        # behind one router. 120 a minute is four times that burst and still a ceiling, while the
        # guessing budget is per account (5 wrong passwords in 15 minutes locks that account) and
        # per address (20 failures an hour), so the two defences that matter do not depend on this.
        "auth": "120/min",
        "live": "300/min",
        "search": "900/min",
    },
    "NUM_PROXIES": int(env("NUM_PROXIES", "0")),
}

SIMPLE_JWT = {
    # Mobile clients only (SECURITY.md s2). Short-lived access, rotating refresh.
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),  # idle: each rotation restarts it
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "ALGORITHM": "HS256",
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
}

# A mobile session ends this long after the password login, however often it is refreshed.
MOBILE_SESSION_ABSOLUTE_SECONDS = 60 * 60 * 24 * 30

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
