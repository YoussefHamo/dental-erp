"""The demo branch's clinics and counters, in the shape the pilot branch really runs.

A fresh demo database has no clinics and no counters: the migration only names the clinics that a
doctor's week already numbers, and the seeds create those weeks afterwards. Every counter view then
opens on nothing, which reads as a broken screen rather than as an empty day. This builds the shape
Youssef described (6 Dec) so a demo opens on real columns:

    عيادة 1 بيدو، عيادة 2 بيدو            -> كونتر بيدو
    عيادة 1..4 كبار                        -> كونتر 1
    عيادة 5..8 كبار                        -> كونتر 2
    عيادة 9..10 كبار                       -> كونتر 3
    عيادة 11..15 كبار                      -> كونتر 4

Demo data only. Nothing here belongs near a real branch, and every name says which clinic it is
because two clinics share each of the numbers 1 and 2.
"""

from __future__ import annotations

from apps.appointments.models import Clinic, Counter, CounterClinic
from apps.core.models import Branch

PEDO_NUMBERS = (1, 2)
ADULT_NUMBERS = tuple(range(1, 16))
# (counter name, which clinics it holds) - his branch, in his order.
COUNTERS = (
    ("كونتر بيدو", [("pedo", 1), ("pedo", 2)]),
    ("كونتر 1", [("adult", 1), ("adult", 2), ("adult", 3), ("adult", 4)]),
    ("كونتر 2", [("adult", 5), ("adult", 6), ("adult", 7), ("adult", 8)]),
    ("كونتر 3", [("adult", 9), ("adult", 10)]),
    ("كونتر 4", [("adult", 11), ("adult", 12), ("adult", 13), ("adult", 14), ("adult", 15)]),
)


def ensure_demo_clinics(branch: Branch) -> dict[tuple[str, int], Clinic]:
    """The branch's clinics and counters, and the mapping a doctor's week is put into.

    Idempotent: a second run finds what the first one made. Returns {("pedo"|"adult", number):
    clinic} so a seed can put each doctor in a clinic by name instead of by a number.
    """
    clinics: dict[tuple[str, int], Clinic] = {}
    sort_order = 1
    for kind, numbers, suffix in (("pedo", PEDO_NUMBERS, "بيدو"), ("adult", ADULT_NUMBERS, "كبار")):
        for number in numbers:
            clinic, _ = Clinic.objects.get_or_create(
                branch=branch,
                name_ar=f"عيادة {number} {suffix}",
                defaults={"sort_order": sort_order},
            )
            clinics[(kind, number)] = clinic
            sort_order += 1
    for index, (name, members) in enumerate(COUNTERS):
        counter, _ = Counter.objects.get_or_create(
            branch=branch, name_ar=name, defaults={"sort_order": index}
        )
        for position, key in enumerate(members):
            CounterClinic.objects.get_or_create(
                counter=counter, clinic=clinics[key], defaults={"position": position}
            )
    return clinics
