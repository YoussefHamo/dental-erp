"""nginx must re-resolve the api's address instead of pinning the one it saw at boot.

With a literal `proxy_pass http://api:8000;` the name is resolved once at startup, so when only the
api redeploys (new address) the web service keeps talking to the old one until it is restarted too:
the site shows no data for minutes. A variable proxy_pass plus a `resolver ... valid=` makes nginx
resolve per request. The config is `default.conf` here and `default.conf.template` on the Railway
deploy branch.
"""

import re
from pathlib import Path

NGINX = Path(__file__).resolve().parents[4] / "frontend" / "nginx"


def _conf() -> str:
    path = next(p for p in (NGINX / "default.conf", NGINX / "default.conf.template") if p.exists())
    return path.read_text()


def test_the_api_is_proxied_through_a_variable_so_it_is_resolved_per_request():
    text = _conf()
    assert "proxy_pass $api_upstream;" in text
    # No literal upstream left in a proxy_pass: that is the pinned-at-boot form.
    assert not re.search(r"^\s*proxy_pass\s+(?!\$)", text, re.M)
    # The variable's value is the one place the upstream is named, and it has no URI part, so the
    # request path reaches the api unchanged.
    value = re.search(r"map \$host \$api_upstream \{\s*default\s+([^;]+);", text)
    assert value and not re.search(r"https?://[^/]+/", value.group(1))


def test_the_resolver_forgets_quickly_and_a_dead_upstream_fails_fast():
    text = _conf()
    assert re.search(r"^resolver\s+\S+.*\bvalid=\d+s;", text, re.M)
    assert "resolver_timeout 3s;" in text
    assert "proxy_connect_timeout 3s;" in text
