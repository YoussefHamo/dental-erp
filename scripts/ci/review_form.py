"""Refuse a head that has no filled-in review form beside it.

The reviewer signs a branch head, not a branch: `docs/reviews/<head-sha>.md` names that exact
commit, carries the boxes they ticked, and names who did it. A form for another commit is not a
sign for this one, so the filename has to be the head.

Usage:
    python3 scripts/ci/review_form.py --head "$(git rev-parse HEAD)"
    python3 scripts/ci/review_form.py --head <sha> --author "Name <mail@example.com>"
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FORM_DIR = Path("docs/reviews")
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]\s*\S")
REVIEWER = re.compile(r"^\s*(?:[-*]\s*)?\**reviewer\**\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


def _head(explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()


def _author(explicit: str | None) -> str:
    if explicit:
        return explicit
    return subprocess.run(
        ["git", "log", "-1", "--format=%an <%ae>"], check=True, capture_output=True, text=True
    ).stdout.strip()


def _names(actor: str) -> set[str]:
    """Every spelling of a person we can compare: the name, and the address inside <...>."""
    found = {actor.strip().lower()}
    match = re.search(r"<([^>]+)>", actor)
    if match:
        found.add(match.group(1).strip().lower())
    name = re.sub(r"<[^>]*>", "", actor).strip().lower()
    if name:
        found.add(name)
    return {n for n in found if n}


def check(head: str, author: str) -> list[str]:
    form = FORM_DIR / f"{head}.md"
    if not form.exists():
        return [f"{form} does not exist: this head has no review form"]
    text = form.read_text(encoding="utf-8")
    problems: list[str] = []
    unticked = [line.strip() for line in text.splitlines() if UNTICKED.match(line)]
    if unticked:
        problems.append(f"{form}: {len(unticked)} box(es) still unticked, first: {unticked[0]}")
    match = REVIEWER.search(text)
    if not match:
        problems.append(f"{form}: no reviewer named (expected a line 'Reviewer: <name>')")
    else:
        reviewer = match.group(1)
        if _names(reviewer) & _names(author):
            problems.append(f"{form}: the reviewer ({reviewer}) is the branch author ({author})")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", help="the commit this branch is signed for (default: HEAD)")
    parser.add_argument("--author", help="the branch author (default: the head commit's author)")
    args = parser.parse_args()

    head = _head(args.head)
    author = _author(args.author)
    problems = check(head, author)
    if not problems:
        print(f"review form present and complete for {head}")
        return 0
    for problem in problems:
        print(problem)
    return 1


if __name__ == "__main__":
    sys.exit(main())
