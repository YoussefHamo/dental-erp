"""Query-string values the API reads as numbers.

A filter that should be a number used to reach the ORM as a string and answer 500 with a trace id
instead of a message (audit, 9 Dec: `/advances/?patient=abc` and three others). Everywhere else
the app refuses a bad value with a 400 and a stable code, so these endpoints do the same instead
of leaving it to the database to raise.
"""

from __future__ import annotations

from apps.core.errors import ValidationFailed


def int_query(request, name: str, code: str) -> int | None:
    """The parameter as an int, None when it is absent, a 400 when it is not a number.

    ASCII digits only: Python's `isdigit()` also accepts Arabic-Indic digits, and a query-string
    id is written by the app, not typed by a person (`apps/chart/services.py` draws the same line
    for a tooth number).
    """
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return None
    if not (raw.isascii() and raw.isdigit()):
        raise ValidationFailed(f"{name} must be a number.", code=code)
    return int(raw)
