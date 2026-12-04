"""Money as whole piasters (MONEY-RULES 1). The only place EGP strings are parsed or written."""

from __future__ import annotations

import re

from apps.core.errors import ValidationFailed

_EGP = re.compile(r"^([0-9]{1,12})(?:\.([0-9]{1,2}))?$")


def parse_egp(value: object, *, field: str = "amount") -> int:
    """'850', '850.5', '850.50' -> piasters. Numbers, negatives and 3 decimals are refused."""
    if not isinstance(value, str) or not (m := _EGP.match(value.strip())):
        raise ValidationFailed(
            "Amount must be a string like 850.00.", field_errors={field: ["invalid_amount"]}
        )
    return int(m.group(1)) * 100 + int((m.group(2) or "0").ljust(2, "0"))


def fmt_egp(piasters: int) -> str:
    sign = "-" if piasters < 0 else ""
    whole, cents = divmod(abs(int(piasters)), 100)
    return f"{sign}{whole}.{cents:02d}"
