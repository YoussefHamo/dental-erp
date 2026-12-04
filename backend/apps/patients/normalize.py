"""Normalisation and validation of the values a patient file is searched and deduplicated by.

Nothing here silently repairs a wrong value: a number that is not an Egyptian phone, or a national
ID that contradicts the birth date, is rejected. Only formatting noise (spaces, dashes, Arabic-Indic
digits, the +20 prefix) is removed, and the raw text is stored beside the canonical value.
"""

from __future__ import annotations

import re
from datetime import date

_DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_MARKS = re.compile(
    "[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]"
)  # marks, tatweel
_LETTER_MAP = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ئ": "ي",
        "ؤ": "و",
        "ة": "ه",
        "ک": "ك",
        "ی": "ي",
    }
)
_MOBILE = re.compile(r"^1[0125]\d{8}$")  # after dropping the leading 0 / country code
_LANDLINE = re.compile(r"^[2-9]\d{7,8}$")


class InvalidPhone(ValueError):
    pass


class InvalidNationalId(ValueError):
    pass


def ascii_digits(value: str) -> str:
    return value.translate(_DIGIT_MAP)


def normalize_phone(raw: str, *, allow_landline: bool = False) -> str:
    """Canonical `+20XXXXXXXXXX`. Raises InvalidPhone when it is not an Egyptian number."""
    text = ascii_digits(raw or "").strip()
    if not re.fullmatch(r"[+\d\s\-().]+", text):
        raise InvalidPhone("Phone must contain digits only.")
    digits = re.sub(r"\D", "", text)
    if text.lstrip().startswith("+") or digits.startswith("00"):
        digits = digits[2:] if digits.startswith("00") else digits
        if not digits.startswith("20"):
            raise InvalidPhone("Only Egyptian numbers (+20) are accepted.")
        national = digits[2:]
    elif digits.startswith("0"):
        national = digits[1:]
    elif digits.startswith("20") and len(digits) >= 11:
        national = digits[2:]
    else:
        raise InvalidPhone("Phone must start with 0 or +20.")
    if _MOBILE.match(national) or (allow_landline and _LANDLINE.match(national)):
        return f"+20{national}"
    raise InvalidPhone("Not a valid Egyptian mobile number.")


def normalize_name(value: str) -> str:
    """Search form of a name: no diacritics or tatweel, unified alef/yeh/heh forms, lowercase,
    single spaces. Stored beside the display name, never shown."""
    text = _ARABIC_MARKS.sub("", value or "").translate(_LETTER_MAP)
    return " ".join(text.lower().split())


GOVERNORATES = {
    "01", "02", "03", "04", "11", "12", "13", "14", "15", "16", "17", "18", "19",
    "21", "22", "23", "24", "25", "26", "27", "28", "29", "31", "32", "33", "34", "35", "88",
}  # fmt: skip


def parse_national_id(raw: str) -> tuple[str, date, str]:
    """Return (id, birth_date, gender) read from a 14-digit Egyptian national ID.

    Checks structure only: century digit, a real calendar date, a known governorate code. The
    final check digit is not verified because its algorithm is not publicly documented, and a
    guessed one would reject real people.
    """
    value = ascii_digits(raw or "").strip()
    if not re.fullmatch(r"\d{14}", value):
        raise InvalidNationalId("National ID must be 14 digits.")
    century = {"2": 1900, "3": 2000}.get(value[0])
    if century is None:
        raise InvalidNationalId("National ID has an invalid century digit.")
    try:
        born = date(century + int(value[1:3]), int(value[3:5]), int(value[5:7]))
    except ValueError:
        raise InvalidNationalId("National ID contains an impossible birth date.") from None
    if value[7:9] not in GOVERNORATES:
        raise InvalidNationalId("National ID has an unknown governorate code.")
    gender = "male" if int(value[12]) % 2 == 1 else "female"
    return value, born, gender


class InvalidCardNumber(ValueError):
    pass


def normalize_card_number(raw: str) -> str:
    """A medical card number as the company printed it: 4 to 30 letters, digits or dashes. Spaces
    are dropped and letters upper-cased so the same card cannot be entered twice."""
    value = "".join(str(raw or "").split()).upper()
    if not re.fullmatch(r"[A-Z0-9-]{4,30}", value):
        raise InvalidCardNumber("Card number: 4 to 30 letters, digits or dashes (Latin only).")
    return value
