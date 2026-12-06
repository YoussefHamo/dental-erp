"""Gunicorn settings for the API container.

The access log is the one place a request is written down and kept. In this app a URL can carry a
patient's name or phone number, because the search screen asks
`GET /api/v1/patients/?q=<what was typed>` (apps/patients/api/views.py). Gunicorn's default line is
the whole request line - `%(r)s` is the raw URI, query string and all - so a name typed at the desk
would sit in the platform's log stream for as long as the platform keeps logs, readable by anyone
who can read them. BACKEND_STANDARDS.md s10 says no logging of PII, and a clinic in Egypt is
disclosing medical data to a hosting provider every time somebody searches.

So the line is built from the method and the path only (`%(m)s` and `%(U)s`; `%(U)s` is PATH_INFO,
which carries no query string). Everything an incident review actually needs stays: who, when,
which endpoint, what status, how many bytes, how long, the user agent, the client address as the
proxy reports it (`X-Forwarded-For`) and the `X-Trace-Id` the response carried, which ties a line to
a log record.

The Referer is deliberately not logged. The search screen keeps what was typed in the page URL, so
every API call made from that page sends it back in the Referer header; logging it would put the
patient's name and phone in the log again. `Referrer-Policy` stays as it is (Django's CSRF check on
HTTPS needs the referrer).

Workers are an environment value because a small PaaS instance cannot hold three; unset means the
same three as before.
"""

from __future__ import annotations

import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
accesslog = "-"
access_log_format = (
    '%(h)s %(l)s %(u)s %(t)s "%(m)s %(U)s %(H)s" %(s)s %(b)s %(L)s "%(a)s" '
    'xff="%({x-forwarded-for}i)s" trace="%({x-trace-id}o)s"'
)
