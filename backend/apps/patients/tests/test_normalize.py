from datetime import date

import pytest

from apps.patients.normalize import (
    InvalidNationalId,
    InvalidPhone,
    normalize_name,
    normalize_phone,
    parse_national_id,
)
from apps.patients.tests.helpers import national_id


@pytest.mark.parametrize(
    "raw",
    ["01002748815", "0100 274 8815", "+201002748815", "00201002748815", "201002748815",
     "٠١٠٠٢٧٤٨٨١٥", "0100-274-8815", "(0100) 2748815"],
)  # fmt: skip
def test_every_way_of_writing_one_mobile_gives_one_canonical_form(raw):
    assert normalize_phone(raw) == "+201002748815"


@pytest.mark.parametrize(
    "raw", ["", "0100274881", "010027488155", "01302748815", "+441002748815", "abc", "1002748815"]
)
def test_wrong_phones_are_rejected_not_repaired(raw):
    with pytest.raises(InvalidPhone):
        normalize_phone(raw)


def test_landlines_only_when_allowed():
    with pytest.raises(InvalidPhone):
        normalize_phone("03 5555 1234")
    assert normalize_phone("03 5555 1234", allow_landline=True) == "+2035555123" + "4"


def test_name_search_form_unifies_arabic_spellings():
    assert normalize_name("  أَحمد   إبراهيم ") == normalize_name("احمد ابراهيم")
    assert normalize_name("فاطمة") == normalize_name("فاطمه")
    assert normalize_name("Ahmed  ALI") == "ahmed ali"


def test_national_id_yields_birth_date_and_gender():
    nid, born, gender = parse_national_id(national_id(date(1992, 11, 2), female=True))
    assert (born, gender) == (date(1992, 11, 2), "female")
    assert parse_national_id(national_id(date(2005, 3, 4)))[1:] == (date(2005, 3, 4), "male")


@pytest.mark.parametrize(
    "bad",
    [
        "123",
        "2920101020001",
        "49201010200013",
        "29213010200013",
        "29202300200013",
        "29201019900013",
    ],
)
def test_bad_national_ids_are_rejected(bad):
    with pytest.raises(InvalidNationalId):
        parse_national_id(bad)


@pytest.mark.django_db
def test_trigram_indexes_exist():
    """Search relies on them. A bare developer database may lack them; CI must not."""
    import os

    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        available = cur.fetchone() is not None
        cur.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'patients_patient'")
        names = {r[0] for r in cur.fetchall()}
    wanted = {"patient_name_trgm", "patient_phone_trgm", "patient_phone2_trgm"}
    if not available and not os.environ.get("CI"):
        pytest.skip("pg_trgm is not installed in this developer database")
    assert wanted <= names


@pytest.mark.django_db
def test_arabic_names_produce_trigrams_so_the_name_index_can_work():
    """On a C-locale cluster show_trgm('شهرزاد') is empty and the GIN index silently matches every
    row. The database must be created with a UTF-8 ctype (compose and CI pin C.UTF-8)."""
    import os

    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        if cur.fetchone() is None and not os.environ.get("CI"):
            pytest.skip("pg_trgm is not installed in this developer database")
        cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        cur.execute("SELECT show_trgm('شهرزاد')")
        trigrams = cur.fetchone()[0]
        cur.execute("SELECT datctype FROM pg_database WHERE datname = current_database()")
        ctype = cur.fetchone()[0]
    assert trigrams, f"no trigrams for an Arabic name: lc_ctype={ctype!r} must be a UTF-8 locale"


@pytest.mark.django_db
def test_arabic_name_search_uses_the_trigram_index():
    """The name condition alone (no branch predicate to steal the plan) must be served by the GIN
    trigram index when sequential scans are disabled."""
    import os

    from django.db import connection

    from apps.patients.models import Patient
    from apps.patients.selectors import _filter_for_query

    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        if cur.fetchone() is None and not os.environ.get("CI"):
            pytest.skip("pg_trgm is not installed in this developer database")
        cur.execute("SET LOCAL enable_seqscan = off")
    plan = Patient._base_manager.filter(_filter_for_query("شهرزاد")).explain()
    assert "patient_name_trgm" in plan, plan
