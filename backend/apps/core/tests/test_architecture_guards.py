"""Guards that fail when someone adds a route, query or model that skips the rules."""

import pathlib
import re

import pytest
from django.db import connection, models
from django.urls import get_resolver
from rest_framework.test import APIClient

from apps.core.errors import NotFoundInBranch
from apps.core.models import Branch, BranchScopedModel, Center
from apps.core.permissions import BranchScopedPermission
from apps.core.selectors import for_user
from apps.core.tests.helpers import logged_in_client

# Every route that may be called without a session. Adding a name here is a security decision.
PUBLIC_ROUTES = {
    "health",
    "auth-csrf",
    "auth-login",
    "auth-token",
    "auth-token-refresh",
    "auth-token-logout",
}


def api_routes():
    found = []

    def walk(patterns, prefix):
        for p in patterns:
            route = prefix + str(p.pattern)
            if hasattr(p, "url_patterns"):
                walk(p.url_patterns, route)
            elif route.startswith("api/"):
                found.append((p.name, re.sub(r"<[^>]*?(\w+)>", "1", route)))

    walk(get_resolver().url_patterns, "")
    return found


def test_there_are_routes_to_check():
    assert len(api_routes()) >= 10


def test_every_route_outside_the_public_allow_list_refuses_anonymous_callers(seeded):
    client = APIClient()
    for name, path in api_routes():
        if name in PUBLIC_ROUTES:
            continue
        for method in ("get", "post", "patch", "put", "delete"):
            status = getattr(client, method)("/" + path, {}, format="json").status_code
            assert status in (401, 403), f"{method.upper()} /{path} ({name}) answered {status}"


def test_the_public_allow_list_has_no_stale_names():
    assert PUBLIC_ROUTES <= {name for name, _ in api_routes()}


# --- BranchScopedPermission and for_user against a real BranchScopedModel -------------------
class ScopedNote(BranchScopedModel):
    body = models.CharField(max_length=40)

    class Meta:
        app_label = "core"


@pytest.fixture
def note_table(db):
    with connection.schema_editor() as editor:
        editor.create_model(ScopedNote)
    # DDL is transactional on PostgreSQL: the test's rollback removes the table again.


def test_for_user_scopes_a_real_branch_scoped_model(note_table, make_user):
    mi, sm = Branch.objects.get(code="MI"), Branch.objects.get(code="SM")
    own = ScopedNote.objects.create(branch=mi, body="mine")
    ScopedNote.objects.create(branch=sm, body="theirs")
    reception = make_user("reception", ["MI"])
    owner = make_user("owner")
    assert list(for_user(ScopedNote.objects.all(), reception)) == [own]
    assert for_user(ScopedNote.objects.all(), owner).count() == 2
    assert for_user(ScopedNote.objects.all(), make_user("reception", [])).count() == 0


def test_for_user_follows_a_related_branch_path(note_table, make_user):
    mi = Branch.objects.get(code="MI")
    ScopedNote.objects.create(branch=mi, body="x")
    qs = for_user(ScopedNote.objects.all(), make_user("reception", ["SM"]), branch_field="branch")
    assert qs.count() == 0


def test_branch_scoped_permission_answers_404_for_another_branch(note_table, make_user):
    mine = ScopedNote.objects.create(branch=Branch.objects.get(code="MI"), body="a")
    foreign = ScopedNote.objects.create(branch=Branch.objects.get(code="SM"), body="b")

    class Req:
        user = make_user("reception", ["MI"])

    perm = BranchScopedPermission()
    assert perm.has_object_permission(Req, object(), mine) is True
    with pytest.raises(NotFoundInBranch):
        perm.has_object_permission(Req, object(), foreign)


def test_inactive_user_gets_no_branches(note_table, make_user):
    ScopedNote.objects.create(branch=Branch.objects.get(code="MI"), body="a")
    user = make_user("owner", is_active=False)
    assert for_user(ScopedNote.objects.all(), user).count() == 0


# --- the raw SQL guard ----------------------------------------------------------------------
FORBIDDEN = re.compile(
    r"\.raw\(|cursor\.execute|\.cursor\(|RawSQL|\.extra\(|connection\.execute|csrf_exempt|CORS_ALLOW_ALL_ORIGINS"
)


def test_no_raw_sql_or_csrf_exemptions_in_application_code():
    root = pathlib.Path(__file__).resolve().parents[3]
    offenders = []
    for path in root.rglob("*.py"):
        if {"tests", "migrations", "venv", ".venv"} & set(path.parts) or path.name == "conftest.py":
            continue
        if FORBIDDEN.search(path.read_text()):
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


def test_the_guard_pattern_catches_each_claimed_class():
    """All three classes the guard claims: raw SQL, CSRF exemption, wildcard CORS.

    Known blind spot: a direct psycopg.connect(...) or connection.connection.execute(...) passes
    this text scan. Code review (CODE_REVIEW.md) is the control for those."""
    raw_sql = [
        "Model.objects.raw(q)",
        "cursor.execute(q)",
        "connection.cursor()",
        "RawSQL(q, [])",
        "qs.extra(where=[q])",
    ]
    csrf = ["@csrf_exempt", "from django.views.decorators.csrf import csrf_exempt"]
    cors = ["CORS_ALLOW_ALL_ORIGINS = True"]
    for sample in raw_sql + csrf + cors:
        assert FORBIDDEN.search(sample), sample
    assert not FORBIDDEN.search("Branch.objects.filter(code='MI')")


def test_centers_exist_for_the_fixture(seeded):
    assert Center.objects.count() == 1


def test_a_logged_in_client_still_reaches_a_protected_route(make_user):
    assert (
        logged_in_client(make_user("reception", ["MI"])).get("/api/v1/auth/me/").status_code == 200
    )
