"""Refuse a head that has no filled-in review form behind it.

The reviewer signs a commit: `docs/reviews/<sha>.md` carries the boxes they ticked and names who
did it. The form cannot be named for the commit that carries it, because adding the form moves the
head, so a form counts when it names any commit the head is built on - short sha or full - and that
commit is reachable from the head. A form for a commit that is not behind this head is not a sign
for it.

The reviewer named in the form must not be the branch author, and that check is not a whole-string
comparison: an author whose name is "Youssef Mohamed Builder" cannot sign as "Builder", so a form
whose reviewer text contains any part of the author's name or the author's address is refused.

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
REVIEWER = re.compile(
    r"^\s*(?:[-*]\s*)?\**reviewer\**\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE
)
SHA_STEM = re.compile(r"^[0-9a-f]{7,40}$")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def _head(explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    return _run("rev-parse", "HEAD").stdout.strip()


def _author(explicit: str | None) -> str:
    if explicit:
        return explicit
    return _run("log", "-1", "--format=%an <%ae>").stdout.strip()


def _resolve(rev: str) -> str | None:
    """The full sha a short sha or full sha stands for, or None if it is not a commit here."""
    done = _run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return done.stdout.strip() or None if done.returncode == 0 else None


def _is_ancestor(commit: str, head: str) -> bool:
    return _run("merge-base", "--is-ancestor", commit, head).returncode == 0


def _author_tokens(author: str) -> set[str]:
    """Every part of the author a reviewer could copy: name words of three letters, and the address."""
    tokens: set[str] = set()
    address = re.search(r"<([^>]+)>", author)
    if address:
        tokens.add(address.group(1).strip().lower())
    name = re.sub(r"<[^>]*>", "", author).strip().lower()
    tokens.update(part for part in re.split(r"[^0-9a-z@._-]+", name) if len(part) >= 3)
    return tokens


def _signs_as_author(reviewer: str, author: str) -> bool:
    """True when the reviewer text is, or contains, any part of the author."""
    text = reviewer.strip().lower()
    whole = author.strip().lower()
    if text == whole:
        return True
    return any(token in text for token in _author_tokens(author))


def _forms(head: str) -> list[Path]:
    """Forms naming a commit the head is built on, the head's own name first."""
    resolved_head = _resolve(head) or head
    found: list[Path] = []
    if not FORM_DIR.is_dir():
        return found
    for form in sorted(FORM_DIR.glob("*.md")):
        if not SHA_STEM.match(form.stem):
            continue
        commit = _resolve(form.stem)
        if commit is None or not _is_ancestor(commit, resolved_head):
            continue
        found.append(form)
    found.sort(key=lambda form: _resolve(form.stem) != resolved_head)
    return found


def _form_problems(form: Path, author: str) -> list[str]:
    text = form.read_text(encoding="utf-8")
    problems: list[str] = []
    unticked = [line.strip() for line in text.splitlines() if UNTICKED.match(line)]
    if unticked:
        problems.append(f"{form}: {len(unticked)} box(es) still unticked, first: {unticked[0]}")
    match = REVIEWER.search(text)
    if not match:
        problems.append(f"{form}: no reviewer named (expected a line 'Reviewer: <name>')")
    elif _signs_as_author(match.group(1), author):
        problems.append(
            f"{form}: the reviewer ({match.group(1)}) is, or names part of, the branch author "
            f"({author})"
        )
    return problems


def check(head: str, author: str) -> list[str]:
    forms = _forms(head)
    if not forms:
        return [f"{FORM_DIR}: no form names a commit reachable from {head}"]
    problems: list[str] = []
    for form in forms:
        found = _form_problems(form, author)
        if not found:
            print(f"using {form} (signed by a reviewer who is not the author)")
            return []
        problems.extend(found)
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
