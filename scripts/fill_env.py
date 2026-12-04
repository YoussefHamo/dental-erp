"""Fill the empty secrets in a freshly copied .env with random values. Local use only."""

import re
import secrets
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
values = {
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    "DEMO_USER_PASSWORD": secrets.token_urlsafe(18),
}
for key, value in values.items():
    text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
open(path, "w", encoding="utf-8").write(text)
