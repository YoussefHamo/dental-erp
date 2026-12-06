"""Production settings, TLS switch and the deploy files (review fixes 1-3, 18)."""

import importlib
import pathlib
import secrets
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

ROOT = pathlib.Path(__file__).resolve().parents[4]
GOOD_KEY = secrets.token_urlsafe(64)  # generated per run, never a committed value


def load_prod(monkeypatch, **env):
    base = {
        "DJANGO_SECRET_KEY": GOOD_KEY,
        "DATABASE_URL": "postgres://u:p@localhost:5432/d",
        "DJANGO_ALLOWED_HOSTS": "clinic.example.org",
    }
    for key, value in {**base, **env}.items():
        monkeypatch.setenv(key, value)
    for name in ("config.settings.prod", "config.settings.base"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    return importlib.import_module("config.settings.prod")


def test_prod_with_tls_on_has_secure_cookies_redirect_and_a_health_exemption(monkeypatch):
    s = load_prod(monkeypatch)
    assert s.SECURE_SSL_REDIRECT is True
    assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE
    assert s.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    assert s.SECURE_REDIRECT_EXEMPT == [r"^api/v1/health/$"]


def test_prod_defaults_to_tls_on_when_the_variable_is_missing(monkeypatch):
    monkeypatch.delenv("TLS_ENABLED", raising=False)
    assert load_prod(monkeypatch).SECURE_SSL_REDIRECT is True


def test_prod_with_tls_explicitly_off_serves_plain_http(monkeypatch):
    s = load_prod(monkeypatch, TLS_ENABLED="0")
    assert not getattr(s, "SECURE_SSL_REDIRECT", False)
    assert not getattr(s, "SESSION_COOKIE_SECURE", False)


@pytest.mark.parametrize(
    "key",
    [
        "short",
        "change-me-" + "x" * 60,
        "k" * 49,
        "django-insecure-" + "a" * 60,
        "test-only-key-" + "z" * 60,
    ],
)
def test_prod_refuses_short_or_placeholder_secret_keys(monkeypatch, key):
    with pytest.raises(ImproperlyConfigured):
        load_prod(monkeypatch, DJANGO_SECRET_KEY=key)


def test_prod_refuses_to_boot_without_allowed_hosts(monkeypatch):
    with pytest.raises(ImproperlyConfigured):
        load_prod(monkeypatch, DJANGO_ALLOWED_HOSTS="")


def test_demo_users_refuse_a_tls_production_setup(seeded, monkeypatch):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.prod")
    monkeypatch.setenv("TLS_ENABLED", "1")
    with pytest.raises(CommandError, match="production"):
        call_command("seed_demo_users")


def test_env_example_ships_no_secrets_and_no_demo_users():
    text = (ROOT / ".env.example").read_text()
    assert "DEMO_USERS_ENABLED=0" in text
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in {"DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "DEMO_USER_PASSWORD"}:
            assert value.split("#")[0].strip() == "", f"{key} must ship empty"


def test_container_never_seeds_automatically():
    cmd = (ROOT / "backend" / "Dockerfile").read_text().split("CMD", 1)[1]
    assert "seed" not in cmd


def test_compose_defaults_to_production_behaviour_and_two_proxies():
    text = (ROOT / "docker-compose.yml").read_text()
    assert "TLS_ENABLED: ${TLS_ENABLED:-1}" in text
    assert "NUM_PROXIES: ${NUM_PROXIES:-1}" in text
    assert "DEMO_USER" not in text


def test_nginx_honours_the_incoming_forwarded_proto_and_appends_forwarded_for():
    text = (ROOT / "frontend" / "nginx" / "default.conf").read_text()
    assert "map $http_x_forwarded_proto $fwd_proto" in text
    assert "X-Forwarded-Proto $fwd_proto" in text
    assert "$proxy_add_x_forwarded_for" in text
    assert "X-Forwarded-Proto $scheme" not in text


def test_nginx_never_reuses_index_html_and_keeps_the_hashed_assets():
    """After a deploy a browser must pick up the new build on the next plain reload: index.html names
    the build, so it is never stored or revalidated by etag, while /assets/ files carry a content
    hash in their name and keep a year-long cache."""
    text = (ROOT / "frontend" / "nginx" / "default.conf").read_text()
    index = text.split("location = /index.html {", 1)[1].split("}", 1)[0]
    assert 'Cache-Control "no-store"' in index
    assert "etag off;" in index and "if_modified_since off;" in index
    # add_header in a location drops the server-level ones, so the block repeats them.
    assert "X-Content-Type-Options" in index and "X-Frame-Options" in index
    assets = text.split("location /assets/ {", 1)[1].split("}", 1)[0]
    assert "max-age=31536000, immutable" in assets
    assert "try_files $uri =404;" in assets
