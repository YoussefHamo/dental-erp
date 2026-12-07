"""After a deploy a browser must pick up the new build on the next plain visit.

index.html names the build, so it is never stored and has no etag to revalidate by; the files under
/assets/ carry a content hash in their name, so they keep a year-long cache. The server config is
`default.conf` here and `default.conf.template` on the Railway deploy branch (same blocks).
"""

from pathlib import Path

NGINX = Path(__file__).resolve().parents[4] / "frontend" / "nginx"


def _conf() -> str:
    path = next(p for p in (NGINX / "default.conf", NGINX / "default.conf.template") if p.exists())
    return path.read_text()


def test_index_html_is_never_stored_or_revalidated_by_etag():
    index = _conf().split("location = /index.html {", 1)[1].split("}", 1)[0]
    assert 'Cache-Control "no-store"' in index
    assert "etag off;" in index and "if_modified_since off;" in index
    # add_header in a location drops the server-level ones, so the block repeats them.
    assert "X-Content-Type-Options" in index and "X-Frame-Options" in index


def test_hashed_assets_keep_their_long_cache_and_a_miss_is_a_404():
    assets = _conf().split("location /assets/ {", 1)[1].split("}", 1)[0]
    assert "max-age=31536000, immutable" in assets
    assert "try_files $uri =404;" in assets


def test_the_access_log_keeps_the_path_and_drops_the_patient_search_query():
    """A patient's name travels in `?q=`; the log line keeps the path and not the query string."""
    conf = _conf()
    log_format = conf.split("log_format noquery", 1)[1].split(";", 1)[0]
    assert "$uri" in log_format
    assert (
        "referer" not in log_format.lower()
    )  # the page URL holds the search; the Referer repeats it
    assert "$http_x_forwarded_for" in log_format  # the client address, for an incident review
    assert "$upstream_http_x_trace_id" in log_format  # ties a line to a log record
    assert "$request " not in log_format and '"$request"' not in log_format
    assert "access_log /var/log/nginx/access.log noquery;" in conf


def test_the_proxy_lets_the_largest_file_the_service_accepts_through():
    """nginx's 1 MB default would answer 413 before the app's own 15 MB / 60 MB limits are asked."""
    api = _conf().split("location /api/ {", 1)[1].split("}", 1)[0]
    assert "client_max_body_size 64m;" in api
