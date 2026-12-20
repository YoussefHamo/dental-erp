"""Strict query-parameter parsers that answer 400 instead of silently ignoring junk."""

from __future__ import annotations

from datetime import date

from .errors import ValidationFailed


def parse_positive_int(raw: str | None, name: str, *, required: bool = False) -> int | None:
    if raw is None or raw == "":
        if required:
            raise ValidationFailed(
                f"المعامل {name} مطلوب",
                code="invalid_param",
                field_errors={name: ["هذا الحقل مطلوب"]},
            )
        return None
    if not raw.isascii() or not raw.isdigit() or int(raw) <= 0:
        raise ValidationFailed(
            f"قيمة غير صالحة للمعامل {name}",
            code="invalid_param",
            field_errors={name: ["يجب أن يكون رقماً صحيحاً موجباً"]},
        )
    return int(raw)


def parse_iso_date(raw: str | None, name: str, *, required: bool = False) -> date | None:
    if raw is None or raw == "":
        if required:
            raise ValidationFailed(
                f"المعامل {name} مطلوب",
                code="invalid_param",
                field_errors={name: ["هذا الحقل مطلوب"]},
            )
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationFailed(
            f"تنسيق تاريخ غير صالح للمعامل {name}",
            code="invalid_param",
            field_errors={name: ["استخدم التنسيق YYYY-MM-DD"]},
        ) from exc
