"""Arabic name and Egyptian mobile normalization helpers."""

from __future__ import annotations

import re

from apps.core.errors import ValidationFailed

_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670]")
_WHITESPACE = re.compile(r"\s+")
_PHONE_CLEAN = re.compile(r"[\s\-()]+")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_EG_MOBILE = re.compile(r"^01[0125]\d{8}$")


def normalize_name(raw: str) -> str:
    """Fold Arabic spelling variants so search matches أحمد/احمد and فاطمة/فاطمه."""
    text = _DIACRITICS.sub("", (raw or "").strip())
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    text = text.replace("ة", "ه").replace("ى", "ي")
    text = _WHITESPACE.sub(" ", text)
    return text.lower()


def normalize_phone(raw: str) -> str:
    """Convert any valid Egyptian mobile format (including Arabic digits) to +201XXXXXXXXX."""
    cleaned = _PHONE_CLEAN.sub("", (raw or "").strip().translate(_ARABIC_DIGITS))
    if cleaned.startswith("+20"):
        local = "0" + cleaned[3:]
    elif cleaned.startswith("0020"):
        local = "0" + cleaned[4:]
    elif cleaned.startswith("20") and len(cleaned) == 12:
        local = "0" + cleaned[2:]
    else:
        local = cleaned

    if not _EG_MOBILE.match(local):
        raise ValidationFailed(
            "رقم الموبايل المصري غير صحيح",
            code="invalid_phone",
            field_errors={
                "phone": ["أدخل رقم موبايل مصري صحيح (11 رقم يبدأ بـ 010 أو 011 أو 012 أو 015)"]
            },
        )
    return "+2" + local
