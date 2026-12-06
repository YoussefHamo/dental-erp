from __future__ import annotations

from datetime import date

import pytest

from apps.billing.models import DoctorBilling, DoctorGrade, Procedure, ProcedurePrice
from apps.core.models import Branch
from apps.core.tests.helpers import logged_in_client
from apps.patients.tests.helpers import payload

PRICES = {  # code -> (specialist, consultant) in piasters
    "FILL": (85_000, 120_000),
    "RCT": (160_000, 220_000),
    "CROWN": (320_000, 450_000),
    "EXAM": (15_000, 25_000),
}


@pytest.fixture
def world(make_user):
    branch = Branch.objects.get(code="MI")
    spec, _ = DoctorGrade.objects.get_or_create(
        code="specialist", defaults={"name_ar": "أخصائي", "sort": 0}
    )
    cons, _ = DoctorGrade.objects.get_or_create(
        code="consultant", defaults={"name_ar": "استشاري", "sort": 1}
    )
    doctor = make_user("doctor", ["MI"])
    consultant = make_user("doctor", ["MI"])
    DoctorBilling.objects.create(doctor=doctor, grade=spec)
    DoctorBilling.objects.create(doctor=consultant, grade=cons)
    procs = {}
    for code, (a, b) in PRICES.items():
        p = Procedure.objects.create(code=code, name_ar=f"إجراء {code}", category="عام")
        procs[code] = p.pk
        ProcedurePrice.objects.create(
            procedure=p, branch=branch, grade=spec, amount_pt=a, effective_from=date(2026, 1, 1)
        )
        ProcedurePrice.objects.create(
            procedure=p, branch=branch, grade=cons, amount_pt=b, effective_from=date(2026, 1, 1)
        )
    users = {
        "reception": make_user("reception", ["MI"]),
        "reception2": make_user("reception", ["MI"]),
        "manager": make_user("branch_manager", ["MI"]),
        "accountant": make_user("accountant", ["MI"]),
        # مراجع الشركات: he answers every refund (MONEY-RULES 39).
        "auditor": make_user("insurance_auditor", ["MI"]),
        "owner": make_user("owner", []),
    }
    clients = {k: logged_in_client(u) for k, u in users.items()}
    reception = clients["reception"]
    patient = reception.post("/api/v1/patients/", payload(), format="json").json()["id"]
    return {
        "branch": branch,
        "doctor": doctor,
        "consultant": consultant,
        "procs": procs,
        "users": users,
        "c": clients,
        "patient": patient,
    }
