import importlib
import io
import secrets
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.models import Branch, User


def make_owner(**extra):
    """The deployment's owner. seed_demo_users deliberately does not create one any more."""
    from apps.core.models import Role
    from apps.core.tests.factories import UserFactory

    fields = {"role": Role.objects.get(code="owner"), "employee_id": "OWNER", "full_name": "مالك"}
    fields.update(extra)
    return UserFactory(**fields)


def run(name, **env):
    out = io.StringIO()
    call_command(name, stdout=out)
    return out.getvalue()


def test_seed_core_is_repeatable(db):
    run("seed_core")
    run("seed_core")
    assert Branch.objects.count() == 6


def test_demo_users_refuse_to_run_unless_enabled(seeded, monkeypatch):
    monkeypatch.delenv("DEMO_USERS_ENABLED", raising=False)
    with pytest.raises(CommandError):
        call_command("seed_demo_users")
    assert not User.objects.exists()


def test_demo_users_refuse_a_weak_password(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "short")
    with pytest.raises(Exception, match="short|too common|at least 10"):
        call_command("seed_demo_users")
    assert not User.objects.exists()


def test_demo_users_refuse_a_database_that_is_not_confirmed_demo(seeded, monkeypatch):
    """The guard is a statement about the database, not a guess from the settings (Youssef, 8 Dec).

    TLS_ENABLED=1 with prod settings is how every real deployment looks, the live centre included,
    so it says nothing about which database this is.
    """
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    monkeypatch.setenv("TLS_ENABLED", "0")
    monkeypatch.delenv("DEMO_DATABASE_CONFIRMED", raising=False)
    with pytest.raises(CommandError, match="DEMO_DATABASE_CONFIRMED"):
        call_command("seed_demo_users")
    assert not User.objects.exists()


def test_demo_users_skip_an_owner_and_log_every_password_they_write(seeded, monkeypatch):
    """An owner account keeps its password, and every account the seed touches leaves a row."""
    from apps.core.models import AuditLog

    owner = make_owner(employee_id="EMP-9001")
    owner.set_password("the-owners-own-passphrase-9")
    owner.save()
    # The id the demo fixture used to carry: an owner sitting there must be skipped, not reset.
    at_demo_id = make_owner(employee_id="EMP-1042")
    at_demo_id.set_password("the-owners-own-passphrase-9")
    at_demo_id.save()
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    out = io.StringIO()
    call_command("seed_demo_users", stdout=out)
    owner.refresh_from_db()
    assert owner.check_password("the-owners-own-passphrase-9")
    assert "skipped EMP-1042: that account is an owner" in out.getvalue()
    at_demo_id.refresh_from_db()
    assert at_demo_id.check_password("the-owners-own-passphrase-9")
    assert not AuditLog.objects.filter(object_id__in=[str(owner.pk), str(at_demo_id.pk)]).exists()
    touched = User.objects.exclude(pk__in=[owner.pk, at_demo_id.pk])
    assert touched.count() == 5  # six demo ids, one of them taken by the owner above
    for user in touched:
        row = AuditLog.objects.get(object_id=str(user.pk))
        assert row.object_type == "core.User"
        # create for an account the seed made, update for one it reset: the same pair seed_owner
        # writes, so the log reads the same whichever seed touched the account.
        assert row.action in ("create", "update")
        assert row.after == {"password_changed": True, "source": "seed_demo_users"}
    # The flag is the only way through, and it is off unless someone types it.
    call_command("seed_demo_users", "--allow-owner-accounts", stdout=io.StringIO())
    at_demo_id.refresh_from_db()
    assert at_demo_id.check_password("local-demo-passphrase-1")


def test_demo_users_get_only_their_branches(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    call_command("seed_demo_users")
    call_command("seed_demo_users")
    assert User.objects.count() == 6
    # No owner in the demo fixture: the owner's account is his, and seed_owner owns it.
    assert not User.objects.filter(role__code="owner").exists()
    reception = User.objects.get(employee_id="EMP-1042")
    assert list(reception.branches.values_list("code", flat=True)) == ["MI"]
    assert reception.check_password("local-demo-passphrase-1")
    reviewer = User.objects.get(employee_id="EMP-5001")
    assert reviewer.role.code == "insurance_auditor"
    assert reviewer.has_permission_code("approvals.decide")
    assert reviewer.check_password("local-demo-passphrase-1")
    assert set(reviewer.branches.values_list("code", flat=True)) == {"MI", "SM", "NS"}


# --- production settings checklist (SECURITY.md s11) ------------------------------------------
def load_prod(monkeypatch, **env):
    base = {
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
        "DATABASE_URL": "postgres://u:p@db:5432/x",
        "DJANGO_ALLOWED_HOSTS": "erp.example.test",
    }
    for key, value in {**base, **env}.items():
        monkeypatch.setenv(key, value)
    for name in ("config.settings.prod", "config.settings.base"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    return importlib.import_module("config.settings.prod")


def test_prod_settings_enforce_https_and_cookie_flags(monkeypatch):
    s = load_prod(monkeypatch)
    assert s.DEBUG is False
    assert s.SECURE_SSL_REDIRECT is True
    assert s.SECURE_HSTS_SECONDS >= 31536000
    assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE
    assert s.SESSION_COOKIE_HTTPONLY and s.SESSION_COOKIE_SAMESITE == "Lax"
    assert s.X_FRAME_OPTIONS == "DENY" and s.SECURE_CONTENT_TYPE_NOSNIFF
    assert s.ALLOWED_HOSTS == ["erp.example.test"]
    assert s.PASSWORD_HASHERS == ["django.contrib.auth.hashers.Argon2PasswordHasher"]


def test_prod_refuses_to_start_without_a_secret_key(monkeypatch):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db/x")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "erp.example.test")
    monkeypatch.delitem(sys.modules, "config.settings.base", raising=False)
    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.base")


def test_prod_refuses_to_start_without_allowed_hosts(monkeypatch):
    with pytest.raises(ImproperlyConfigured):
        load_prod(monkeypatch, DJANGO_ALLOWED_HOSTS="")


def test_no_wildcard_cors_or_csrf_exempt_in_the_codebase():
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[3]
    offenders = []
    for path in root.rglob("*.py"):
        if "tests" in path.parts or "venv" in path.parts:
            continue
        text = path.read_text()
        if "csrf_exempt" in text or "CORS_ALLOW_ALL_ORIGINS" in text or ".raw(" in text:
            offenders.append(str(path))
    assert offenders == []


def test_seed_demo_builds_a_full_demo_and_is_repeatable(seeded, monkeypatch):
    make_owner()
    from apps.billing.models import Invoice, Shift
    from apps.patients.models import Patient

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    call_command("seed_demo")
    call_command("seed_demo")
    assert Patient.objects.count() == 7  # 6 cash + 1 corporate
    assert Invoice.objects.count() == 2 and not Invoice.objects.filter(number=None).exists()
    # Both invoices sit on the demo's own day, not on the day the command ran: two seeded days
    # compared side by side must not show one day's money on another day's screen.
    from django.utils import timezone

    from apps.billing.management.commands.seed_demo import BASE_DAY

    assert set(Invoice.objects.values_list("invoice_date", flat=True)) == {BASE_DAY}
    assert all(inv.issued_at.date() == BASE_DAY for inv in Invoice.objects.all())
    # The payment too, not only the invoice: it is taken after the invoice is issued, so a stamp
    # that runs before the payment dates nothing (the reviewer found a cash payment carrying the
    # moment the command ran against an invoice dated 2026-12-05).
    from apps.billing.models import Payment

    assert Payment.objects.count() == 1
    paid = Payment.objects.get()
    assert paid.received_at.date() == BASE_DAY
    assert not Payment.objects.filter(received_at__date=timezone.localdate()).exists()
    corporate = Invoice.objects.get(company__isnull=False)
    assert corporate.medical_card_number == "NC-2026-0042" and corporate.total_pt > 0
    from apps.insurance.models import Company

    assert Company.objects.count() == 2
    assert Shift.objects.filter(closed_at__isnull=True).count() == 1
    assert {"accountant", "doctor"} <= set(User.objects.values_list("role__code", flat=True))


def test_seed_demo_makes_a_placeholder_owner_only_when_there_is_none(seeded, monkeypatch):
    """The one-command demo needs an owner to attribute company money to, and must not make one when
    the database already has the centre's own (Youssef, 8 Dec: a seed never writes an owner's
    password)."""
    from apps.core.models import AuditLog, Role

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    call_command("seed_demo")
    placeholder = User.objects.get(employee_id="EMP-CENTRE-OWNER")
    assert placeholder.role.code == "owner"
    assert placeholder.check_password("local-demo-passphrase-1")
    assert AuditLog.objects.filter(object_id=str(placeholder.pk), action="create").exists()
    # Run again with a real owner present: the placeholder is not touched, no second owner appears.
    placeholder.set_password("the-owners-own-passphrase-9")
    placeholder.save()
    call_command("seed_demo")
    placeholder.refresh_from_db()
    assert placeholder.check_password("the-owners-own-passphrase-9")
    assert User.objects.filter(role=Role.objects.get(code="owner")).count() == 1


def test_seed_demo_refuses_unless_enabled_and_writes_nothing(db, monkeypatch):
    monkeypatch.delenv("DEMO_USERS_ENABLED", raising=False)
    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not User.objects.exists() and not Branch.objects.exists()


def test_demo_rerun_resets_passwords_and_marks_patients(seeded, monkeypatch):
    from apps.patients.models import Patient

    owner = make_owner()
    owner.set_password("the-owners-own-passphrase-9")
    owner.save()

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "first-demo-passphrase-1")
    call_command("seed_demo")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "second-demo-passphrase-2")
    call_command("seed_demo")
    # Every demo account, and not the owner: the seed no longer writes an owner's password.
    for u in User.objects.exclude(role__code="owner"):
        assert u.check_password("second-demo-passphrase-2")
    # The owner is the account the seed must not write, and this is the full seed_demo path a
    # developer actually runs: two reruns and his password is still his (reviewer, 8 Dec).
    owner.refresh_from_db()
    assert owner.check_password("the-owners-own-passphrase-9")
    assert set(Patient.objects.values_list("source", flat=True)) == {"DEMO"}
    manager = User.objects.get(employee_id="EMP-2001")
    assert set(manager.branches.values_list("code", flat=True)) == {"MI", "SM", "NS"}


def test_seed_demo_chart_money_runs_on_a_clean_demo_and_is_repeatable(seeded, monkeypatch):
    make_owner()
    """The chart seed completes procedures, and completing bills them: it must work on a clean DB.

    Reviewer, 5 Dec: it crashed with "that procedure is already on an invoice" on a fresh seed,
    because it billed entries the completions had already put on the draft.
    """
    from apps.billing.models import Invoice, InvoiceStatus

    monkeypatch.setenv("DEMO_USERS_ENABLED", "1")
    monkeypatch.setenv("DEMO_DATABASE_CONFIRMED", "1")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "local-demo-passphrase-1")
    call_command("seed_demo")
    call_command("seed_demo_chart_money")
    call_command("seed_demo_chart_money")  # safe to run twice
    made = Invoice.objects.get(notes__startswith="فاتورة من الإجراءات")
    assert made.number is not None  # issued
    assert made.total_pt > 0
    # Three completed procedures, and now one numbered bill each rather than three lines on one
    # bill: the seed completes tooth 16 root canal, 26 root canal and 36 crown, and every one of
    # them issued its own bill at completion. So the count to hold is three bills of one line, and
    # the money is the three frozen patient shares - not "three lines on one invoice", which was
    # the shape before a completion billed.
    from apps.chart.models import ToothEntry

    entries = list(
        ToothEntry.objects.filter(
            patient=made.patient, status="completed", invoice_line__isnull=False
        ).select_related("invoice_line")
    )
    assert len(entries) == 3
    bills = {e.invoice_line.invoice for e in entries}
    assert len(bills) == 3, "one numbered bill per completed procedure"
    for bill in bills:
        assert bill.status == InvoiceStatus.ISSUED and bill.number
        assert bill.lines.filter(is_deleted=False).count() == 1
    assert sum(b.total_pt for b in bills) == sum(e.patient_share_pt for e in entries)
    assert made in bills
