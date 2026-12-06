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
