import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.models import Branch
from apps.patients.tests.helpers import client_for, payload

URL = "/api/v1/patients/"

PEOPLE = [
    ("أحمد إبراهيم محمود", "01001112223"),
    ("احمد ابراهيم السيد", "01114445556"),
    ("فاطمة الزهراء عادل", "01227778889"),
    ("Mona Abdallah", "01551112224"),
]


@pytest.fixture
def mi(make_user):
    client = client_for(make_user)
    for name, phone in PEOPLE:
        assert (
            client.post(URL, payload(full_name=name, phone_raw=phone), format="json").status_code
            == 201
        )
    return client


def names(client, q):
    return sorted(r["full_name"] for r in client.get(URL, {"q": q}).json()["results"])


def test_name_search_is_arabic_aware_and_partial(mi):
    assert names(mi, "احمد") == sorted(["أحمد إبراهيم محمود", "احمد ابراهيم السيد"])
    assert names(mi, "أحمد ابراهيم") == sorted(["أحمد إبراهيم محمود", "احمد ابراهيم السيد"])
    assert names(mi, "ابراهيم محمود") == ["أحمد إبراهيم محمود"]
    assert names(mi, "فاطمه") == ["فاطمة الزهراء عادل"]  # ة / ه
    assert names(mi, "زهرا") == ["فاطمة الزهراء عادل"]  # middle of a name
    assert names(mi, "mona") == ["Mona Abdallah"]
    assert names(mi, "زياد") == []


def test_phone_search_in_any_format_and_partial(mi):
    assert names(mi, "01114445556") == ["احمد ابراهيم السيد"]
    assert names(mi, "+20 111 444 5556") == ["احمد ابراهيم السيد"]
    assert names(mi, "0111444") == ["احمد ابراهيم السيد"]
    assert names(mi, "٠١١١٤٤٤٥٥٥٦") == ["احمد ابراهيم السيد"]


def test_file_number_search_full_and_loose(mi):
    assert names(mi, "MI-000003") == ["فاطمة الزهراء عادل"]
    assert names(mi, "mi 3") == ["فاطمة الزهراء عادل"]
    assert names(mi, "mi000003") == ["فاطمة الزهراء عادل"]
    assert names(mi, "000003") == ["فاطمة الزهراء عادل"]
    assert names(mi, "03") == ["فاطمة الزهراء عادل"]
    # One character searches too: reception types one or two digits at least (Main, 6 Dec).
    assert names(mi, "3") == ["فاطمة الزهراء عادل"]


def test_national_id_search(make_user):
    from datetime import date

    from apps.patients.tests.helpers import national_id

    client = client_for(make_user)
    nid = national_id(date(1992, 11, 2), female=True)
    client.post(URL, payload(national_id=nid), format="json")
    assert len(client.get(URL, {"q": nid}).json()["results"]) == 1
    assert len(client.get(URL, {"q": nid[:8]}).json()["results"]) == 1


def test_search_is_one_query_for_the_list_and_has_no_per_row_queries(mi):
    with CaptureQueriesContext(connection) as small:
        mi.get(URL, {"q": "احمد"})
    for i in range(10):
        mi.post(URL, payload(full_name=f"احمد علي {i}ب", phone_raw=f"010{i}0000000"), format="json")
    with CaptureQueriesContext(connection) as large:
        mi.get(URL, {"q": "احمد"})
    assert len(large) == len(small)  # no N+1: same queries for 2 rows or 12
    assert len(large) <= 10  # session, user, role, permissions, branches, page, hint


def test_results_are_paginated(mi):
    for i in range(5):
        mi.post(
            URL, payload(full_name=f"باسم عادل {i}ج", phone_raw=f"011{i}1111111"), format="json"
        )
    page = mi.get(URL, {"page_size": 3}).json()
    assert len(page["results"]) == 3 and page["next"]


def test_search_never_crosses_branches_and_hints_only_on_exact_identifiers(make_user):
    sm = client_for(make_user, "reception", ("SM",))
    sm.post(URL, payload(full_name="خالد عمر حسن", phone_raw="01099998888"), format="json")
    mi = client_for(make_user, "reception", ("MI",))
    by_name = mi.get(URL, {"q": "خالد"}).json()
    assert by_name["results"] == [] and by_name["other_branches"] == []  # no fishing by name
    by_phone = mi.get(URL, {"q": "01099998888"}).json()
    assert by_phone["results"] == [] and by_phone["other_branches"] == [""]
    assert "خالد" not in str(by_phone) and "SM" not in str(by_phone["other_branches"])
    by_file = mi.get(URL, {"q": "SM-000001"}).json()
    assert by_file["results"] == [] and by_file["other_branches"] == [""]
    partial = mi.get(URL, {"q": "0109999"}).json()
    assert partial["other_branches"] == []


def test_owner_search_has_no_hint_because_nothing_is_hidden(make_user):
    sm = client_for(make_user, "reception", ("SM",))
    sm.post(URL, payload(), format="json")
    owner = client_for(make_user, "owner", ())
    body = owner.get(URL, {"q": "01002748815"}).json()
    assert len(body["results"]) == 1 and body["other_branches"] == []


def test_deleted_patients_are_not_found(make_user):
    manager = client_for(make_user, "branch_manager", ("MI",))
    pid = manager.post(URL, payload(), format="json").json()["id"]
    manager.delete(f"{URL}{pid}/", {"reason": "mistake"}, format="json")
    assert manager.get(URL, {"q": "01002748815"}).json()["results"] == []


def test_query_text_with_wildcards_is_treated_literally(mi):
    assert names(mi, "%") == []
    assert names(mi, "_") == []
    assert Branch.objects.count() == 6


def test_a_whole_number_is_answered_from_the_prefix_index(mi):
    """A ten-digit number is a prefix of the stored +20 value, so it must not fall back to a scan."""
    for typed in ["01114445556", "0111 444 5556", "0111-444-5556", "+201114445556", "1114445556"]:
        assert names(mi, typed) == ["احمد ابراهيم السيد"], typed
    # The short forms still match anywhere inside the number, which is what reception relies on.
    assert names(mi, "4445556") == ["احمد ابراهيم السيد"]
    assert names(mi, "14445") == ["احمد ابراهيم السيد"]
    with CaptureQueriesContext(connection) as caught:
        mi.get(URL, {"q": "01114445556"})
    sql = " ".join(q["sql"] for q in caught.captured_queries)
    assert "+201114445556%" in sql, sql
    assert "'%1114445556%'" not in sql, sql


def test_one_character_searches_and_answers_one_page(mi):
    """Reception types one or two digits at least, so a single character is a real search. It
    costs one patient query and comes back as one page of at most twenty rows."""
    with CaptureQueriesContext(connection) as caught:
        body = mi.get(URL, {"q": "ا"}).json()
    assert {r["full_name"] for r in body["results"]} == {
        "أحمد إبراهيم محمود",
        "احمد ابراهيم السيد",
        "فاطمة الزهراء عادل",
    }
    assert len([q for q in caught.captured_queries if "patients_patient" in q["sql"]]) <= 2


def test_a_search_page_is_twenty_rows_and_carries_no_count(mi):
    for i in range(24):
        mi.post(
            URL, payload(full_name=f"سلمى حسن {i}ج", phone_raw=f"0121234{i:04d}"), format="json"
        )
    body = mi.get(URL, {"q": "سلمى", "page_size": 100}).json()
    assert len(body["results"]) == 20
    assert body["next"] and "count" not in body


def test_search_has_its_own_throttle_scope_and_nothing_else_moved():
    """A receptionist types faster than a person clicks (Main, 6 Dec): the search endpoint gets its
    own scope, and every other endpoint keeps the ordinary one it had."""
    from config.settings import base as base_settings

    from apps.core.throttling import AnonThrottle, SearchThrottle, UserThrottle
    from apps.patients.api.views import PatientListCreateView

    rates = base_settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    ordinary = int(rates["user"].split("/")[0])
    assert ordinary == 100  # the rest of the app did not move
    assert rates["anon"].split("/")[0] == "100"
    # 120/min, not the 10 this asserted before: base.py raised the sign-in rate in 9dae176 ("a
    # branch can sign in at nine") and this line was left behind (Main, 6 Dec).
    assert rates["auth"].split("/")[0] == "120"
    search = int(rates["search"].split("/")[0])
    assert search >= 400 and search > ordinary * 3
    assert SearchThrottle.scope == "search"

    # The scope applies to a search, and listing without a text keeps the ordinary throttles.
    class _Req:
        def __init__(self, params):
            self.query_params = params

    view = PatientListCreateView()
    view.request = _Req({"q": "نورهان"})
    assert [type(t) for t in view.get_throttles()] == [SearchThrottle]
    view.request = _Req({})
    assert [type(t) for t in view.get_throttles()] == [AnonThrottle, UserThrottle]


def test_a_long_file_number_is_found_by_the_desk(mi):
    """The live file numbers run past six digits (MI-120030032) and the desk types them
    (Youssef, 6 Dec). A partial code stays exact, so it finds nothing instead of guessing."""
    from apps.patients.models import Patient

    # The signal holds a file number to its first value, so the row is written as it would have
    # been at creation rather than edited.
    Patient.objects.filter(file_number="MI-000003").update(file_number="MI-120030032")
    assert names(mi, "MI-120030032") == ["فاطمة الزهراء عادل"]
    assert names(mi, "mi 120030032") == ["فاطمة الزهراء عادل"]
    assert names(mi, "MI-12003") == []
    assert names(mi, "MI-1200300321") == []
