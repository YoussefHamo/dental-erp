from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.appointments.models import Appointment, AppointmentStatus, Clinic, WaitlistEntry
from apps.core.models import AuditAction, AuditLog, RoleCode
from apps.patients.services.patients import create_patient

CAIRO_TZ = ZoneInfo("Africa/Cairo")
# Fixed future weekday (Wednesday 2026-12-23, weekday=2)
TEST_DAY = date(2026, 12, 23)


def _iso(h: int, m: int, d: date = TEST_DAY) -> str:
    return datetime.combine(d, time(h, m), tzinfo=CAIRO_TZ).isoformat()


@pytest.fixture
def setup_branch(seeded, make_user):
    mi = seeded["MI"]
    sm = seeded["SM"]
    owner, _ = make_user(role=RoleCode.OWNER)
    mgr, _ = make_user(role=RoleCode.BRANCH_MANAGER, branches=["MI"])
    rec_mi, _ = make_user(role=RoleCode.RECEPTION, branches=["MI"])
    rec_sm, _ = make_user(role=RoleCode.RECEPTION, branches=["SM"])
    doc1, _ = make_user(role=RoleCode.DOCTOR, branches=["MI"], full_name="د. أحمد (DEMO)")
    doc2, _ = make_user(role=RoleCode.DOCTOR, branches=["MI"], full_name="د. سلمى (DEMO)")
    c1 = Clinic.objects.create(branch=mi, name="عيادة 1", display_order=1, created_by=owner)
    c2 = Clinic.objects.create(branch=mi, name="عيادة 2", display_order=2, created_by=owner)
    p1 = create_patient(
        user=rec_mi, branch_id=mi.pk, full_name="مريض أول (DEMO)", phone="01001111111"
    )
    p2 = create_patient(
        user=rec_mi, branch_id=mi.pk, full_name="مريض ثاني (DEMO)", phone="01002222222"
    )
    return {
        "mi": mi,
        "sm": sm,
        "owner": owner,
        "mgr": mgr,
        "rec_mi": rec_mi,
        "rec_sm": rec_sm,
        "doc1": doc1,
        "doc2": doc2,
        "c1": c1,
        "c2": c2,
        "p1": p1,
        "p2": p2,
    }


def test_booking_and_db_overlap_exclusion(setup_branch, auth_client):
    s = setup_branch
    client = auth_client(s["rec_mi"])

    r1 = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "clinic": s["c1"].pk,
            "starts_at": _iso(10, 0),
            "duration_minutes": 45,
        },
        format="json",
    )
    assert r1.status_code == 201
    appt_id = r1.json()["id"]
    assert AuditLog.objects.filter(
        actor=s["rec_mi"], action=AuditAction.CREATE, resource_type="appointment"
    ).exists()

    # Exact/partial overlap on same doctor -> 409 slot_conflict from ExclusionConstraint
    overlap_doc = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "doctor": s["doc1"].pk,
            "clinic": s["c2"].pk,
            "starts_at": _iso(10, 30),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert overlap_doc.status_code == 409
    assert overlap_doc.json()["error"]["code"] == "slot_conflict"

    # Partial overlap on same clinic with a different doctor -> 409 slot_conflict
    overlap_clinic = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "doctor": s["doc2"].pk,
            "clinic": s["c1"].pk,
            "starts_at": _iso(10, 15),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert overlap_clinic.status_code == 409
    assert overlap_clinic.json()["error"]["code"] == "slot_conflict"

    # Adjacent booking (10:45 right after 10:00+45) succeeds ([) range)
    adj = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "doctor": s["doc1"].pk,
            "clinic": s["c1"].pk,
            "starts_at": _iso(10, 45),
            "duration_minutes": 15,
        },
        format="json",
    )
    assert adj.status_code == 201

    # Cancelling the first appointment frees its slot and increments freed_slots_count
    st = client.post(
        f"/api/v1/appointments/{appt_id}/status/",
        {"status": AppointmentStatus.CANCELLED},
        format="json",
    )
    assert st.status_code == 200
    assert st.json()["status"] == AppointmentStatus.CANCELLED

    day = client.get(f"/api/v1/appointments/day/?branch={s['mi'].pk}&date={TEST_DAY.isoformat()}")
    assert day.status_code == 200
    assert day.json()["freed_slots_count"] == 1

    rebook = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "doctor": s["doc1"].pk,
            "clinic": s["c1"].pk,
            "starts_at": _iso(10, 0),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert rebook.status_code == 201


def test_validation_hours_breaks_and_midnight_close(setup_branch, auth_client):
    s = setup_branch
    mgr_client = auth_client(s["mgr"])
    rec_client = auth_client(s["rec_mi"])

    # Invalid alignment & invalid duration rejected
    assert (
        rec_client.post(
            "/api/v1/appointments/",
            {
                "branch": s["mi"].pk,
                "patient": s["p1"].pk,
                "doctor": s["doc1"].pk,
                "starts_at": _iso(10, 7),
                "duration_minutes": 30,
            },
            format="json",
        ).status_code
        == 400
    )
    assert (
        rec_client.post(
            "/api/v1/appointments/",
            {
                "branch": s["mi"].pk,
                "patient": s["p1"].pk,
                "doctor": s["doc1"].pk,
                "starts_at": _iso(10, 0),
                "duration_minutes": 25,
            },
            format="json",
        ).status_code
        == 400
    )

    # Set branch hours closing at 00:00 (midnight = end of day 24:00)
    assert (
        mgr_client.put(
            f"/api/v1/branches/{s['mi'].pk}/hours/",
            {
                "weekday": TEST_DAY.weekday(),
                "is_closed": False,
                "open_time": "09:00",
                "close_time": "00:00",
            },
            format="json",
        ).status_code
        == 200
    )
    # Before open_time rejected
    before = rec_client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "starts_at": _iso(8, 30),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert before.status_code == 400
    assert before.json()["error"]["code"] == "outside_branch_hours"

    # Late booking ending exactly at midnight 00:00 allowed
    late = rec_client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "starts_at": _iso(23, 30),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert late.status_code == 201

    # Invalid branch hours (close <= open when not 00:00) rejected
    assert (
        mgr_client.put(
            f"/api/v1/branches/{s['mi'].pk}/hours/",
            {
                "weekday": TEST_DAY.weekday(),
                "is_closed": False,
                "open_time": "15:00",
                "close_time": "12:00",
            },
            format="json",
        ).status_code
        == 400
    )

    # Configure doctor schedule with break 14:00-15:00
    assert (
        mgr_client.put(
            f"/api/v1/branches/{s['mi'].pk}/doctor-schedules/",
            {
                "doctor": s["doc1"].pk,
                "weekday": TEST_DAY.weekday(),
                "clinic": s["c1"].pk,
                "start_time": "10:00",
                "end_time": "18:00",
                "break_start": "14:00",
                "break_end": "15:00",
            },
            format="json",
        ).status_code
        == 200
    )
    brk = rec_client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "doctor": s["doc1"].pk,
            "starts_at": _iso(13, 45),
            "duration_minutes": 30,
        },
        format="json",
    )
    assert brk.status_code == 400
    assert brk.json()["error"]["code"] == "during_doctor_break"


def test_reschedule_soft_delete_and_all_eight_statuses(setup_branch, auth_client):
    s = setup_branch
    client = auth_client(s["rec_mi"])
    created = client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "starts_at": _iso(11, 0),
            "duration_minutes": 30,
        },
        format="json",
    )
    appt_id = created.json()["id"]

    moved = client.patch(
        f"/api/v1/appointments/{appt_id}/",
        {"doctor": s["doc2"].pk, "starts_at": _iso(13, 0), "duration_minutes": 60},
        format="json",
    )
    assert moved.status_code == 200
    assert moved.json()["doctor"] == s["doc2"].pk
    assert moved.json()["duration_minutes"] == 60

    for status_val in AppointmentStatus.values:
        payload = {"status": status_val}
        if status_val == AppointmentStatus.POSTPONED:
            payload["postponed_to"] = (
                datetime.combine(TEST_DAY + timedelta(days=2), time(12, 0), tzinfo=CAIRO_TZ)
            ).isoformat()
        res = client.post(f"/api/v1/appointments/{appt_id}/status/", payload, format="json")
        assert res.status_code == 200
        assert res.json()["status"] == status_val

    deleted = client.delete(f"/api/v1/appointments/{appt_id}/")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/appointments/{appt_id}/").status_code == 404
    assert Appointment.objects.filter(pk=appt_id).count() == 0
    assert Appointment.all_objects.filter(pk=appt_id, is_deleted=True).count() == 1


def test_waitlist_fifo_promote_and_remove(setup_branch, auth_client):
    s = setup_branch
    client = auth_client(s["rec_mi"])

    w1 = client.post(
        "/api/v1/waitlist/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "wait_date": TEST_DAY.isoformat(),
            "duration_minutes": 30,
        },
        format="json",
    )
    w2 = client.post(
        "/api/v1/waitlist/",
        {
            "branch": s["mi"].pk,
            "patient": s["p2"].pk,
            "wait_date": TEST_DAY.isoformat(),
            "duration_minutes": 45,
        },
        format="json",
    )
    assert w1.status_code == 201 and w2.status_code == 201

    day = client.get(f"/api/v1/appointments/day/?branch={s['mi'].pk}&date={TEST_DAY.isoformat()}")
    wl = day.json()["waitlist"]
    assert [row["position"] for row in wl] == [1, 2]
    assert [row["id"] for row in wl] == [w1.json()["id"], w2.json()["id"]]

    prom = client.post(
        f"/api/v1/waitlist/{w1.json()['id']}/promote/",
        {"doctor": s["doc1"].pk, "clinic": s["c1"].pk, "starts_at": _iso(15, 0)},
        format="json",
    )
    assert prom.status_code == 201
    assert prom.json()["patient"] == s["p1"].pk
    assert WaitlistEntry.objects.get(pk=w1.json()["id"]).status == "promoted"

    rm = client.delete(f"/api/v1/waitlist/{w2.json()['id']}/")
    assert rm.status_code == 204
    assert WaitlistEntry.objects.get(pk=w2.json()["id"]).status == "removed"


def test_idor_404_role_matrix_and_query_count(setup_branch, auth_client, django_assert_num_queries):
    s = setup_branch
    mi_client = auth_client(s["rec_mi"])
    sm_client = auth_client(s["rec_sm"])
    doc_client = auth_client(s["doc1"])
    mgr_client = auth_client(s["mgr"])

    appt = mi_client.post(
        "/api/v1/appointments/",
        {
            "branch": s["mi"].pk,
            "patient": s["p1"].pk,
            "doctor": s["doc1"].pk,
            "starts_at": _iso(12, 0),
            "duration_minutes": 30,
        },
        format="json",
    ).json()
    wl = mi_client.post(
        "/api/v1/waitlist/",
        {"branch": s["mi"].pk, "patient": s["p2"].pk, "wait_date": TEST_DAY.isoformat()},
        format="json",
    ).json()

    # Cross-branch IDOR masked as 404 everywhere
    assert (
        sm_client.get(
            f"/api/v1/appointments/day/?branch={s['mi'].pk}&date={TEST_DAY.isoformat()}"
        ).status_code
        == 404
    )
    assert sm_client.get(f"/api/v1/appointments/{appt['id']}/").status_code == 404
    assert (
        sm_client.patch(
            f"/api/v1/appointments/{appt['id']}/", {"notes": "x"}, format="json"
        ).status_code
        == 404
    )
    assert (
        sm_client.post(
            f"/api/v1/appointments/{appt['id']}/status/", {"status": "confirmed"}, format="json"
        ).status_code
        == 404
    )
    assert sm_client.delete(f"/api/v1/appointments/{appt['id']}/").status_code == 404
    assert sm_client.delete(f"/api/v1/waitlist/{wl['id']}/").status_code == 404
    assert (
        sm_client.post(
            f"/api/v1/waitlist/{wl['id']}/promote/",
            {"doctor": s["doc1"].pk, "starts_at": _iso(16, 0)},
            format="json",
        ).status_code
        == 404
    )

    # Role matrix: doctor can view & change status, cannot book or edit settings
    assert doc_client.get(f"/api/v1/appointments/day/?branch={s['mi'].pk}").status_code == 200
    assert (
        doc_client.post(
            f"/api/v1/appointments/{appt['id']}/status/", {"status": "arrived"}, format="json"
        ).status_code
        == 200
    )
    assert (
        doc_client.post(
            "/api/v1/appointments/",
            {
                "branch": s["mi"].pk,
                "patient": s["p2"].pk,
                "doctor": s["doc1"].pk,
                "starts_at": _iso(16, 0),
                "duration_minutes": 30,
            },
            format="json",
        ).status_code
        == 403
    )
    assert doc_client.get(f"/api/v1/branches/{s['mi'].pk}/schedule-settings/").status_code == 403
    assert mi_client.get(f"/api/v1/branches/{s['mi'].pk}/schedule-settings/").status_code == 403
    assert mgr_client.get(f"/api/v1/branches/{s['mi'].pk}/schedule-settings/").status_code == 200

    # Hot day-schedule query count stays bounded (<= 10)
    with django_assert_num_queries(8):
        res = mi_client.get(
            f"/api/v1/appointments/day/?branch={s['mi'].pk}&date={TEST_DAY.isoformat()}"
        )
    assert res.status_code == 200
