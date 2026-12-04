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
