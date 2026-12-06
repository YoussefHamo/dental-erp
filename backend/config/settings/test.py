import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-key-not-a-secret-0123456789abcdef0123456789")
os.environ.setdefault("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/dental_test")

from .base import *  # noqa: E402, F403

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only; never prod
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", "/tmp/dental-test-media")  # noqa: S108 - a test run's own scratch dir
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100000/min",
        "user": "100000/min",
        "auth": "100000/min",
        "live": "100000/min",
        "search": "100000/min",
    },
}
