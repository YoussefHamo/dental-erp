from datetime import date

from apps.core.tests.helpers import logged_in_client

VALID_ID = "29201010200017"  # born 1992-01-01 (century 2, 920101), Alexandria (02), male (…01 7)


def payload(**over):
    base = {
        "full_name": "نورهان سيد عبد الحميد",
        "phone_raw": "0100 274 8815",
        "gender": "female",
        "birth_date": "1992-11-02",
    }
    base.update(over)
    return base


def national_id(born: date, *, female: bool = False, gov: str = "02") -> str:
    century = "2" if born.year < 2000 else "3"
    serial = "0002" if female else "0001"  # 4th digit of the serial: odd male, even female
    return f"{century}{born:%y%m%d}{gov}{serial}{3}"


def client_for(make_user, role="reception", branches=("MI",)):
    return logged_in_client(make_user(role, list(branches)))
