import pytest

from apps.core.models import Branch, Center, Role, User
from apps.core.permissions_registry import ALL_PERMISSIONS, ROLE_MATRIX, RoleCode
from apps.core.selectors import allowed_branch_ids, branches_for_user, for_user
from apps.core.services.bootstrap import ensure_center_and_branches, sync_roles


def test_six_branches_seeded_with_spec_codes(seeded):
    assert list(Branch.objects.values_list("code", flat=True)) == [
        "AG",
        "HV",
        "MI",
        "NS",
        "SM",
        "WD",
    ]
    assert Center.objects.count() == 1
    assert Branch.objects.get(code="MI").name_ar == "ميامي"


def test_seeding_is_idempotent(seeded):
    ensure_center_and_branches()
    sync_roles()
    assert Branch.objects.count() == 6
    assert Role.objects.count() == len(RoleCode)


@pytest.mark.parametrize("code", [c.value for c in RoleCode])
def test_role_matrix_matches_database(seeded, code):
    role = Role.objects.get(code=code)
    assert set(role.permissions.values_list("codename", flat=True)) == set(ROLE_MATRIX[code])
    assert role.all_branches is (code == RoleCode.OWNER)


def test_every_role_is_in_the_matrix_and_uses_known_permissions():
    assert set(ROLE_MATRIX) == {c.value for c in RoleCode}
    for codenames in ROLE_MATRIX.values():
        assert codenames <= ALL_PERMISSIONS


def test_only_owner_can_manage_roles_and_branches():
    owners = [c for c, perms in ROLE_MATRIX.items() if "roles.manage" in perms]
    assert owners == [RoleCode.OWNER]
    assert [c for c, p in ROLE_MATRIX.items() if "branches.manage" in p] == [RoleCode.OWNER]


def test_soft_delete_hides_the_row_and_keeps_it(seeded):
    branch = Branch.objects.get(code="HV")
    branch.delete()
    assert not Branch.objects.filter(code="HV").exists()
    row = Branch.all_objects.get(code="HV")
    assert row.is_deleted and row.deleted_at is not None


def test_queryset_hard_delete_is_disabled(seeded):
    with pytest.raises(NotImplementedError):
        Branch.objects.all().delete()


def test_scoped_user_sees_only_assigned_branches(make_user):
    user = make_user("reception", ["MI", "SM"])
    assert set(branches_for_user(user).values_list("code", flat=True)) == {"MI", "SM"}


def test_owner_sees_every_branch(make_user):
    owner = make_user("owner")
    assert branches_for_user(owner).count() == 6


def test_user_without_branches_sees_nothing(make_user):
    assert allowed_branch_ids(make_user("reception")) == set()


def test_inactive_user_sees_nothing(make_user):
    user = make_user("owner")
    user.is_active = False
    assert allowed_branch_ids(user) == set()


def test_for_user_filters_by_branch_field(make_user):
    user = make_user("doctor", ["NS"])
    codes = for_user(Branch.objects.all(), user, branch_field="pk")
    assert list(codes.values_list("code", flat=True)) == ["NS"]


def test_employee_id_is_normalised_and_email_unique_ignoring_case(seeded):
    role = Role.objects.get(code="reception")
    User.objects.create_user("emp-77", "x" * 12, full_name="A", role=role, email="A@x.test")
    assert User.objects.get(employee_id="EMP-77")
    with pytest.raises(Exception):  # noqa: B017 - IntegrityError from the unique constraint
        User.objects.create_user("EMP-78", "x" * 12, full_name="B", role=role, email="a@X.test")
