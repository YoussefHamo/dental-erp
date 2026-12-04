"""Fill the empty secrets in a .env with random values. Local use only.

    python scripts/fill_env.py .env            fill .env (it must already exist)
    python scripts/fill_env.py .env --create   copy .env.example first; do nothing if .env exists
"""

import os
import re
import secrets
import shutil
import sys

path = sys.argv[1]
if "--create" in sys.argv[2:]:
    if os.path.exists(path):
        print(f"{path} already exists, left as it is.")
        sys.exit(0)
    shutil.copyfile(os.path.join(os.path.dirname(path) or ".", ".env.example"), path)
text = open(path, encoding="utf-8").read()
values = {
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    "DEMO_USER_PASSWORD": secrets.token_urlsafe(18),
}
for key, value in values.items():
    text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
open(path, "w", encoding="utf-8").write(text)
print(f"Created {path} with generated secrets.")
