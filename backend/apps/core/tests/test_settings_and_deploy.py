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


def test_demo_users_refuse_prod_settings_without_a_confirmed_demo_database(seeded, monkeypatch):
    """Production settings and TLS are not a statement about which database this is.

    The live centre runs exactly these settings, so the old guard was a guess that happened to read
    "production" - and the seed reset the owner's password there. The flag is the statement.
    """
    from django.core.management import call_command
    from django.core.management.base import CommandError

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.prod")
    monkeypatch.setenv("TLS_ENABLED", "1")
    monkeypatch.delenv("DEMO_DATABASE_CONFIRMED", raising=False)
    with pytest.raises(CommandError, match="DEMO_DATABASE_CONFIRMED"):
        call_command("seed_demo_users")


def test_demo_users_run_on_a_confirmed_database_under_prod_settings(seeded, monkeypatch):
    """The other half of the same guard: prod settings plus the typed flag is a demo seed that runs.

    The live host and a demo host look identical in the settings, so the flag is what decides. With
    it typed the command must do its work - and still not write the owner's password.
    """
    from django.core.management import call_command

    from apps.core.models import Role, User
    from apps.core.tests.factories import UserFactory

    owner = UserFactory(role=Role.objects.get(code="owner"), employee_id="EMP-9001")
    owner.set_password("the-owners-own-passphrase-9")
    owner.save()
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.prod")
    monkeypatch.setenv("TLS_ENABLED", "1")
    call_command("seed_demo_users")
    assert User.objects.filter(employee_id="EMP-1042").exists()
    assert User.objects.get(employee_id="EMP-1042").check_password("local-demo-passphrase-1")
    owner.refresh_from_db()
    assert owner.check_password("the-owners-own-passphrase-9")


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
    text = (ROOT / "frontend" / "nginx" / "default.conf.template").read_text()
    assert "map $http_x_forwarded_proto $fwd_proto" in text
    assert "X-Forwarded-Proto $fwd_proto" in text
    assert "$proxy_add_x_forwarded_for" in text
    assert "X-Forwarded-Proto $scheme" not in text


def test_nginx_upstream_is_the_env_var_so_a_paas_can_point_it_at_its_private_hostname():
    template = (ROOT / "frontend" / "nginx" / "default.conf.template").read_text()
    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text()
    assert "default ${API_PROXY_TARGET};" in template  # the proxy_pass variable carries it
    # The image default is the compose service name, so `docker compose up` is unchanged.
    assert "ENV API_PROXY_TARGET=http://api:8000" in dockerfile
    # Unfiltered envsubst would blank nginx's own $variables; only our one variable may render.
    assert "NGINX_ENVSUBST_FILTER=^(API_PROXY_TARGET|NGINX_LOCAL_RESOLVERS)$" in dockerfile
    assert "resolver ${NGINX_LOCAL_RESOLVERS} ipv6=off valid=5s;" in template


def test_the_api_logs_the_path_and_not_the_query_string():
    """The search URL carries a patient's name, so the access log must not keep the query.

    SECURITY.md s9 and BACKEND_STANDARDS.md s10: no PII in logs. Gunicorn's default line is the raw
    request line (`%(r)s`), query string included, so the format is stated instead.
    """
    import runpy

    conf_path = ROOT / "backend" / "gunicorn.conf.py"
    conf = conf_path.read_text()
    fmt = runpy.run_path(str(conf_path))["access_log_format"]
    assert "%(U)s" in fmt  # PATH_INFO: no query string
    assert "%(r)s" not in fmt  # the raw URI: the query string
    assert "%(f)s" not in fmt and "referer" not in fmt.lower()  # the Referer repeats the page URL
    assert "%({x-forwarded-for}i)s" in fmt  # the client address, for an incident review
    assert "%({x-trace-id}o)s" in fmt  # ties a line to a log record
    assert "accesslog" in conf


def test_the_container_is_served_by_that_configuration():
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
    assert "gunicorn -c gunicorn.conf.py" in dockerfile
    assert "--access-logformat" not in dockerfile  # one place for the format, not two


def test_every_api_answer_is_marked_no_store_in_every_environment():
    from config.settings import base

    assert "apps.core.middleware.ApiNoStoreMiddleware" in base.MIDDLEWARE


def test_gunicorn_workers_are_settable_for_small_instances():
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
    conf = (ROOT / "backend" / "gunicorn.conf.py").read_text()
    assert "ENV GUNICORN_WORKERS=3" in dockerfile
    assert 'os.environ.get("GUNICORN_WORKERS", "3")' in conf  # the conf file reads the env var
    assert "--workers" not in dockerfile  # one place for the worker count, not two


def test_the_resolver_asks_for_ipv4_only_because_the_api_listens_on_ipv4_only():
    text = (ROOT / "frontend" / "nginx" / "default.conf.template").read_text()
    line = next(ln for ln in text.splitlines() if ln.startswith("resolver "))
    assert (
        "ipv6=off" in line
    )  # an AAAA answer would be tried first and refused, then retried on IPv4
