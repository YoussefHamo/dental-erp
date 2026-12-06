from __future__ import annotations


def egp(piasters: int) -> str:
    return f"{piasters // 100}.{piasters % 100:02d}"


def open_shift(world, who="reception", float_pt=0):
    r = world["c"][who].post(
        "/api/v1/shifts/",
        {"branch": world["branch"].pk, "opening_float": egp(float_pt)},
        format="json",
    )
    assert r.status_code == 201, r.json()
    return r.json()


def line(world, code="FILL", quantity=1, **extra):
    return {"procedure": world["procs"][code], "quantity": quantity, **extra}


def draft(world, who="reception", lines=None, **extra):
    body = {
        "patient": world["patient"],
        "doctor": world["doctor"].pk,
        "lines": lines if lines is not None else [line(world)],
        **extra,
    }
    return world["c"][who].post("/api/v1/invoices/", body, format="json")


def issued(world, who="reception", lines=None, **extra):
    r = draft(world, who, lines, **extra)
    assert r.status_code == 201, r.json()
    i = world["c"][who].post(f"/api/v1/invoices/{r.json()['id']}/issue/")
    assert i.status_code == 200, i.json()
    return i.json()


def pay(world, invoice_id, amount_pt, who="reception", method="cash", **extra):
    body = {"method": method, "amount": egp(amount_pt), **extra}
    return world["c"][who].post(f"/api/v1/invoices/{invoice_id}/payments/", body, format="json")


def code_of(response) -> str:
    return response.json()["error"]["code"]


def refund_request(world, payment_id, amount_pt, who="reception", reason="المريض رجع الخدمة"):
    """The desk asks for money back (MONEY-RULES 39). Nothing moves yet."""
    return world["c"][who].post(
        "/api/v1/refund-requests/new/",
        {"payment": payment_id, "amount": egp(amount_pt), "reason": reason},
        format="json",
    )


def approve_refund(world, request_id, who="auditor", note=""):
    body = {"decision": "approve"}
    if note:
        body["note"] = note
    return world["c"][who].post(
        f"/api/v1/refund-requests/{request_id}/decide/", body, format="json"
    )


def pay_refund(world, request_id, who="reception"):
    """The desk pays an approved refund out, in the payer's own open shift."""
    return world["c"][who].post(f"/api/v1/refund-requests/{request_id}/pay/", {}, format="json")


def refund_now(
    world,
    payment_id,
    amount_pt,
    reason="المريض رجع الخدمة",
    requester="reception",
    approver="auditor",
    payer="reception",
):
    """The whole path, asserted: ask, approve, pay out. Returns the paid request as JSON."""
    asked = refund_request(world, payment_id, amount_pt, requester, reason)
    assert asked.status_code == 201, asked.json()
    answered = approve_refund(world, asked.json()["id"], approver)
    assert answered.status_code == 200, answered.json()
    paid = pay_refund(world, asked.json()["id"], payer)
    assert paid.status_code == 200, paid.json()
    return paid.json()
