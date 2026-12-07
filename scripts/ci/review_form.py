"""Refuse a head that has no filled-in review form behind it.

The reviewer signs a commit: `docs/reviews/<sha>.md` carries the boxes they ticked and names who
did it. The form cannot be named for the commit that carries it, because adding the form moves the
head, so a form counts when it names the head or one of its parents - one step back, which is all
the `git am` that adds the form needs - and nothing further back. A form naming an older commit is a
sign for that older commit, not for this head: accepting it would let one old form sign every branch
built on main from then on, which is the opposite of what this gate is for.

A merge commit has more than one parent, and what it brings in is the branch on its other side. So
a merge counts as signed when a form names the head, any of its parents, or the commit just under a
parent it brings in - because that is where the form sits in the way this repo applies one: the
reviewer's form is a commit on top of the branch tip, so the merge's second parent is the form
commit and the form itself names that commit's parent. The first parent is main's own history, which
was signed when it landed, so the extra step is taken only on the sides the merge brings in. Without
this a pull-request merge - the shape main's branch protection asks for - would be a head no form
can ever name, and the gate would refuse a correctly reviewed landing.

Two checks on the form itself, because a name is not an identity:

  * The reviewer line must not be, or contain, any part of the branch author: their name words,
    their address, or their initials (`Y.M.` for `Youssef Mohamed Builder`).
  * The commit that added the form must not be authored by the branch author's own address. That
    is the check a string cannot do: an author who signs in another script, or under their name in
    Arabic, is still the same address in git.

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
# `- [ ]` counts as unticked whether or not there is text after it.
UNTICKED = re.compile(r"^\s*[-*]\s*\[ \]")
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
    """Who wrote the work under review: the last commit that is not a review form.

    Not the head commit: after `git am` the head *is* the form commit, and the person who wrote
    the form is the reviewer. Reading the author off the head made the gate refuse every form that
    had been applied the way this repo applies them.
    """
    if explicit:
        return explicit
    code = _run(
        "log", "-1", "--format=%an <%ae>", "--", ".", ":(exclude)docs/reviews"
    ).stdout.strip()
    return code or _run("log", "-1", "--format=%an <%ae>").stdout.strip()


def _resolve(rev: str) -> str | None:
    """The full sha a short sha or full sha stands for, or None if it is not a commit here."""
    done = _run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return done.stdout.strip() or None if done.returncode == 0 else None


def _signed_commits(head: str) -> list[str]:
    """The head, then the commits a form may name.

    A normal commit has one parent, so this is the head and the commit before it. A merge commit
    also counts the branches it brings in: their tips, and the commit just under each of those,
    because the reviewer's form is a commit on top of the tip it names. Nothing further back - a
    form naming an older commit signs that commit, not this head.
    """
    resolved = _resolve(head) or head
    allowed = [resolved]
    parents = _run("rev-list", "--parents", "-n", "1", resolved).stdout.split()[1:]
    allowed.extend(parents)
    for brought_in in parents[1:]:
        # The reviewer's form is a commit on top of the branch tip, so the branch arrives at the
        # merge as a form commit whose own parent is the tip the form names.
        under = _run("rev-parse", "--verify", "--quiet", f"{brought_in}^1").stdout.strip()
        if under:
            allowed.append(under)
    return allowed


def _author_name(author: str) -> str:
    return re.sub(r"<[^>]*>", "", author).strip().lower()


def _author_email(author: str) -> str:
    address = re.search(r"<([^>]+)>", author)
    return address.group(1).strip().lower() if address else author.strip().lower()


def _author_tokens(author: str) -> set[str]:
    """Every part of the author a reviewer could copy: name words of three letters, and the address."""
    tokens: set[str] = set()
    tokens.add(_author_email(author))
    tokens.update(
        part for part in re.split(r"[^0-9a-z@._-]+", _author_name(author)) if len(part) >= 3
    )
    return tokens


def _author_initials(author: str) -> set[str]:
    return {word[0] for word in re.split(r"[^a-z]+", _author_name(author)) if word}


def _signs_as_author(reviewer: str, author: str) -> bool:
    """True when the reviewer text is, contains, or initials any part of the author."""
    text = reviewer.strip().lower()
    if text == author.strip().lower():
        return True
    if any(token in text for token in _author_tokens(author)):
        return True
    letters = re.sub(r"[^a-z]", "", text)
    return len(letters) >= 2 and set(letters) <= _author_initials(author)


def _form_author(form: Path) -> str:
    """The address that committed the form."""
    return _run("log", "-1", "--format=%ae", "--", str(form)).stdout.strip().lower()


def _forms(head: str) -> list[Path]:
    """Forms naming the head or its first parent, the head's own name first."""
    signed = _signed_commits(head)
    found: list[Path] = []
    if not FORM_DIR.is_dir():
        return found
    for form in sorted(FORM_DIR.glob("*.md")):
        if not SHA_STEM.match(form.stem):
            continue
        if _resolve(form.stem) not in signed:
            continue
        found.append(form)
    found.sort(key=lambda form: _resolve(form.stem) != signed[0])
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
    committer = _form_author(form)
    if committer and committer == _author_email(author):
        problems.append(
            f"{form}: the form was committed by the branch author's own address ({committer}); "
            f"the reviewer commits the form"
        )
    return problems


def check(head: str, author: str) -> list[str]:
    forms = _forms(head)
    if not forms:
        return [
            f"{FORM_DIR}: no form names {head} or its first parent: this head has no review form"
        ]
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
