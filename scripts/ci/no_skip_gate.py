"""Refuse a skip, an only, or a disabled test added without a reason on the same line.

A skip that nobody explains is how a red suite turns green without anyone fixing it, and an
`.only` silently drops every other test in the file from the run. Both are allowed here - there
are legitimate skips in this repo (it.skipIf in the error sweep, pytest.skip on pg_trgm in the
patients normalisation test) - but each one has to say why on its own line, where the reader and
the reviewer see it beside the marker.

A reason is a quoted string of at least three characters in the call (`pytest.skip("...")`,
`@pytest.mark.skip(reason="...")`, `it.skipIf(!x)("name", ...)`) or a comment of at least three
characters after it (`# ...`, `// ...`). A bare `#` is not a reason.

Only lines this branch adds are checked, so the rule never rewrites history.

Usage:
    python3 scripts/ci/no_skip_gate.py                # against origin/main, or HEAD~1
    python3 scripts/ci/no_skip_gate.py --base <ref>
    git diff -U0 main...HEAD | python3 scripts/ci/no_skip_gate.py --stdin
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

# The markers, and the comment that must sit on the same line as a reason for one.
MARKERS = (
    "pytest.skip",
    "pytest.mark.skip",
    "pytest.mark.xfail",
    "it.skip",
    "it.only",
    "test.skip",
    "test.only",
    "describe.only",
    "describe.skip",
    "test.describe.only",
    ".skip(",
    ".only(",
)
SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
# Three characters of actual text: a bare "#" or "# " is not a reason.
COMMENT_REASON = re.compile(r"(?:#|//)\s*\S{3,}")
# A quoted string that is the skip's own argument: pytest.skip("no pg_trgm here").
QUOTED_REASON = re.compile(r"""["'][^"'\n]{3,}["']""")
# A keyword reason: @pytest.mark.skip(reason="not on this database").
KEYWORD_REASON = re.compile(r"""reason\s*=\s*["'][^"'\n]{3,}["']""")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def _base(explicit: str | None) -> str:
    if explicit:
        return explicit
    for candidate in ("origin/main", "main"):
        if subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", candidate],
            capture_output=True,
        ).returncode == 0:
            return candidate
    return "HEAD~1"


def _diff(base: str) -> str:
    return _git("diff", "-U0", "--no-color", f"{base}...HEAD", "--", *[f"*{s}" for s in SUFFIXES])


def _reason_after(line: str, marker_at: int, marker: str) -> bool:
    """A comment, a keyword reason, or - for pytest.skip itself - its own argument.

    The first string inside `it.only("name", ...)` is the test's name, not a reason, so a quoted
    string alone does not excuse an `only` or a `test.skip`.
    """
    tail = line[marker_at:]
    if COMMENT_REASON.search(tail) or KEYWORD_REASON.search(tail):
        return True
    return marker.startswith("pytest.skip") and bool(QUOTED_REASON.search(tail))


def check(diff: str) -> list[str]:
    problems: list[str] = []
    path = ""
    line_no = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:]
            continue
        if path.startswith("scripts/ci/"):
            # The gate's own source names every marker it looks for; it is not test code.
            continue
        if raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            line_no = int(match.group(1)) if match else 0
            continue
        if not raw.startswith("+") or raw.startswith("+++"):
            continue
        added = raw[1:]
        stripped = added.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            line_no += 1
            continue
        for marker in MARKERS:
            at = added.find(marker)
            if at == -1:
                continue
            # Only a call counts: `pytest.skip("...")`. A quoted mention of the marker, such as
            # this file's own list of them, is not a skip.
            if not added[at + len(marker) :].startswith("("):
                continue
            if _reason_after(added, at, marker):
                # Excused: do not let a shorter marker inside this one (test.skip inside
                # pytest.skip) flag the same line again.
                break
            problems.append(
                f"{path}:{line_no}: {marker} with no reason on the same line: {stripped}"
            )
            break
        line_no += 1
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", help="git ref to diff against (default: origin/main, then HEAD~1)"
    )
    parser.add_argument("--stdin", action="store_true", help="read a unified diff from stdin")
    args = parser.parse_args()

    diff = sys.stdin.read() if args.stdin else _diff(_base(args.base))
    problems = check(diff)
    if not problems:
        print("no skip or only marker added without a reason on the same line")
        return 0
    print("A skip or an only needs its reason on the same line, for example:")
    print('    pytest.skip("pg_trgm is not installed in this database")')
    print('    @pytest.mark.skip(reason="not on this database")')
    print('    it.skipIf(!hasTrgm)("prefix search", ...)  // needs the pg_trgm extension')
    print()
    for problem in problems:
        print(problem)
    return 1


if __name__ == "__main__":
    sys.exit(main())
