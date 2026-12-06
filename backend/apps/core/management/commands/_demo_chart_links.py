"""The chart's seeded types, and the demo price each one bills as.

The types come from a migration and the prices from `seed_demo`, so the link between them cannot
live in either one: a chart entry completes at a price, and without the link completing it raises
"No chart procedure type for CONS" (reviewer, 6 Dec, on six different databases). This module is
the one place that mapping lives; `seed_demo` applies it when it creates the prices, and the seeds
that need a chart apply it again, which is cheap and idempotent.
"""

from __future__ import annotations

from apps.chart.models import ProcedureType

LINKS = {
    "composite1": "COMP",
    "composite2": "COMP",
    "composite3": "COMP",
    "composite5": "COMP",
    "cosmetic_filling": "COMP",
    "root_canal": "RCT",
    "crown": "CROWN-ZR",
    "cleaning": "SCALE",
    "extraction": "EXT",
    # A consultation is charted as the catch-all type: it is the only one left, and it is what
    # seed_demo_day bills as CONS.
    "other": "CONS",
}

NAMES = {
    "composite1": "كمبوزيت كلاس 1",
    "composite2": "كمبوزيت كلاس 2",
    "composite3": "كمبوزيت كلاس 3",
    "composite5": "كمبوزيت كلاس 5",
    "cosmetic_filling": "حشو تجميلي",
    "root_canal": "علاج عصب",
    "crown": "تاج",
    "cleaning": "تنظيف جير",
    "extraction": "خلع",
    "other": "أخرى",
}
COLOR = "#2563EB"


def ensure_chart_links() -> int:
    """Point each chart type at its demo price. Returns how many links it wrote."""
    from apps.billing.models import Procedure

    procedures = {p.code: p for p in Procedure.objects.all()}
    written = 0
    for sort, (code, procedure_code) in enumerate(LINKS.items()):
        procedure = procedures.get(procedure_code)
        if procedure is None:
            continue
        kind, _ = ProcedureType.objects.get_or_create(
            code=code, defaults={"name_ar": NAMES[code], "color": COLOR, "sort": sort}
        )
        if kind.billing_procedure_id != procedure.pk:
            kind.billing_procedure = procedure
            kind.save(update_fields=["billing_procedure", "updated_at"])
            written += 1
    return written
