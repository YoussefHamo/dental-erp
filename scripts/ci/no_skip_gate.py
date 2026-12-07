"""Refuse a skip, an only, or a disabled test added without a reason on the same line.

A skip that nobody explains is how a red suite turns green without anyone fixing it, and an
`.only` silently drops every other test in the file from the run. Both are allowed here - there
are legitimate skips in this repo (it.skipIf in the error sweep, pytest.skip on pg_trgm in the
patients normalisation test) - but each one has to say why beside the marker, where the reader and
the reviewer see it: on the marker's own line, or on one of the lines the call wraps onto when the
formatter breaks a long reason.

A reason is a quoted string of at least three characters in the call (`pytest.skip("...")`,
`@pytest.mark.skip(reason="...")`, `self.skipTest("...")`), a `reason=` keyword, or a comment of at
least three characters after it (`# ...`, `// ...`). A bare `#` is not a reason. Where the first
string is the test's name rather than a reason (`it.skip("name", ...)`, `xit("name", ...)`,
`it.todo("name")`), only a comment or a `reason=` keyword counts.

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

# (name, pattern, does its own argument count as a reason).
# Longer names come before the shorter ones they contain; every pattern ends at the call's "(".
MARKERS = (
    ("pytest.skip", r"pytest\.skip\(", True),
    ("pytest.mark.skip", r"pytest\.mark\.skip\(", True),
    ("pytest.mark.xfail", r"pytest\.mark\.xfail\(", False),
    ("test.describe.only", r"\btest\.describe\.only\(", False),
    ("describe.skip", r"\bdescribe\.skip\(", False),
    ("describe.only", r"\bdescribe\.only\(", False),
    ("it.skipIf", r"\bit\.skipIf\(", False),
    ("test.skipIf", r"\btest\.skipIf\(", False),
    ("it.skip", r"\bit\.skip\(", False),
    ("it.only", r"\bit\.only\(", False),
    ("it.todo", r"\bit\.todo\(", False),
    ("test.skip", r"\btest\.skip\(", False),
    ("test.only", r"\btest\.only\(", False),
    ("test.todo", r"\btest\.todo\(", False),
    ("xdescribe", r"\bxdescribe\(", False),
    ("xit", r"\bxit\(", False),
    ("skipTest", r"\bskipTest\(", True),
    ("importorskip", r"\bimportorskip\(", False),
    (".skip", r"\.skip\(", False),
    (".only", r"\.only\(", False),
)
MARKERS_RE = tuple((name, re.compile(pattern), quoted) for name, pattern, quoted in MARKERS)
SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue")
# Three characters of actual text: a bare "#" or "# " is not a reason.
COMMENT_REASON = re.compile(r"(?:#|//)\s*\S{3,}")
QUOTED_REASON = re.compile(r"""["'][^"'\n]{3,}["']""")
KEYWORD_REASON = re.compile(r"""reason\s*=\s*["'][^"'\n]{3,}["']""")
# How far down a wrapped call the reason may sit: a formatted skip is two or three lines.
WRAP_LOOKAHEAD = 5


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


def _reason_in(text: str, quoted_counts: bool) -> bool:
    if COMMENT_REASON.search(text) or KEYWORD_REASON.search(text):
        return True
    return quoted_counts and bool(QUOTED_REASON.search(text))


def _call_is_open(tail: str) -> bool:
    """True when the call the marker opens is not closed on its own line."""
    return tail.count("(") > tail.count(")")


def check(diff: str) -> list[str]:
    problems: list[str] = []
    for path, block in _blocks(diff):
        if path.startswith("scripts/ci/"):
            # The gate's own source names every marker it looks for; it is not test code.
            continue
        for index, (line_no, added) in enumerate(block):
            stripped = added.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("//"):
                continue
            for name, pattern, quoted in MARKERS_RE:
                found = pattern.search(added)
                if found is None:
                    continue
                tail = added[found.end() - 1 :]
                if _reason_in(tail, quoted):
                    break
                if _call_is_open(tail):
                    wrapped = [text for _, text in block[index + 1 : index + 1 + WRAP_LOOKAHEAD]]
                    if any(_reason_in(text, quoted) for text in wrapped):
                        break
                problems.append(
                    f"{path}:{line_no}: {name} with no reason beside it: {stripped}"
                )
                break
    return problems


def _blocks(diff: str) -> list[tuple[str, list[tuple[int, str]]]]:
    """Each file's added lines, as (path, [(line number, text)]), in diff order."""
    path = ""
    blocks: list[tuple[str, list[tuple[int, str]]]] = []
    current: list[tuple[int, str]] = []
    line_no = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:]
            current = []
            blocks.append((path, current))
            continue
        if raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            line_no = int(match.group(1)) if match else 0
            continue
        if not raw.startswith("+") or raw.startswith("+++"):
            continue
        if not blocks:
            blocks.append((path, current))
        current.append((line_no, raw[1:]))
        line_no += 1
    return [(name, lines) for name, lines in blocks if lines]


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
        print("no skip or only marker added without a reason beside it")
        return 0
    print("A skip or an only needs its reason beside it, for example:")
    print('    pytest.skip("pg_trgm is not installed in this database")')
    print('    @pytest.mark.skip(reason="not on this database")')
    print('    it.skipIf(!hasTrgm)("prefix search", ...)  // needs the pg_trgm extension')
    print()
    for problem in problems:
        print(problem)
    return 1


if __name__ == "__main__":
    sys.exit(main())
