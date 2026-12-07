"""One case per hole these two gates have had, run against the gates themselves.

A gate that is fixed without a test per hole is a gate we find broken again in a month, so every
case below is a hole that was found by attacking the gate: it fails on the gate as it was, and it
has to pass here. Run it with `python3 scripts/ci/selftest.py`; it needs only python3 and git, no
pytest, so the gates job can run it without installing anything.

Exit 0 when every case behaves, 1 with the cases that did not.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE / "no_skip_gate.py"
FORM = HERE / "review_form.py"
AUTHOR = "Youssef Mohamed Builder <builder@users.noreply.github.com>"
REVIEWER_MAIL = "reviewer@instinct.local"
BUILDER_MAIL = "builder@users.noreply.github.com"
CLEAN = (
    "# Code Review\n"
    "## 1. Correctness\n"
    "- [x] checked\n"
    "## 5. Reviewer sign-off\n"
    "- Reviewer: ERP standing reviewer (independent task agent)\n"
)
FAILURES: list[str] = []


def _run(args: list[str], stdin: str | None = None, cwd: Path | None = None):
    return subprocess.run(
        [sys.executable, *args], input=stdin, capture_output=True, text=True, cwd=cwd
    )


def _expect(name: str, refused: bool, expect_refused: bool, detail: str = "") -> None:
    if refused == expect_refused:
        print(f"  ok    {name}")
        return
    wanted = "refuse" if expect_refused else "accept"
    print(f"  FAIL  {name}: wanted the gate to {wanted}, it did not. {detail}".strip())
    FAILURES.append(name)


def _diff(path: str, lines: list[str]) -> str:
    body = "".join(f"+{line}\n" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n{body}"
    )


# (name, path, the added lines, must the gate refuse it?)
SKIP_CASES = [
    ("a quoted reason is a reason", "tests/t.py", ['pytest.skip("no pg_trgm here")'], False),
    (
        "a reason= keyword is a reason",
        "tests/t.py",
        ['@pytest.mark.skip(reason="not on this database")'],
        False,
    ),
    (
        "a reason the formatter wrapped onto the next line still counts",
        "tests/t.py",
        ["pytest.skip(", '    "no pg_trgm in this database"', ")"],
        False,
    ),
    ("a bare # is not a reason", "tests/t.py", ['pytest.skip("#")'], True),
    ("an empty string is not a reason", "tests/t.py", ['pytest.skip("")'], True),
    ("self.skipTest() with no reason", "tests/t.py", ["self.skipTest()"], True),
    (
        "self.skipTest() with a reason",
        "tests/t.py",
        ['self.skipTest("waiting on the clinic fixture")'],
        False,
    ),
    ("pytest.importorskip() with no reason", "tests/t.py", ['pytest.importorskip("pg_trgm")'], True),
    ("xit() with no reason", "tests/a.ts", ['xit("one case", () => {})'], True),
    ("xdescribe() with no reason", "tests/a.ts", ['xdescribe("a block", () => {})'], True),
    ("it.todo() with no reason", "tests/a.ts", ['it.todo("later")'], True),
    ("it.skip() where the first string is the name", "tests/a.ts", ['it.skip("a test", () => {})'], True),
    (
        "it.skip() with a reason on the line",
        "tests/a.ts",
        ['it.skip("a test", () => {}) // flaky until the clinic fixture lands'],
        False,
    ),
    ("exit(1) is not xit()", "tests/t.py", ["exit(1)"], False),
]

# (name, path, added lines) - each must be refused, and each was invisible before.
PATHSPEC_CASES = [
    ("it.only in a .mjs file", "frontend/src/a.mjs", ['it.only("one", () => {})']),
    ("it.only in a .vue file", "frontend/src/a.vue", ['it.only("one", () => {})']),
]


def skip_gate_cases() -> None:
    print("no_skip_gate.py")
    for name, path, lines, expect_refused in SKIP_CASES:
        done = _run([str(GATE), "--stdin"], stdin=_diff(path, lines))
        _expect(name, done.returncode != 0, expect_refused, done.stdout.strip()[-120:])
    repo = Path(tempfile.mkdtemp(prefix="skipgate-"))
    try:
        _git(repo, "init", "-q")
        _commit(repo, "base", BUILDER_MAIL, {"a.txt": "one\n"})
        for name, path, lines in PATHSPEC_CASES:
            target = repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            _commit(repo, f"add {path}", BUILDER_MAIL, {path: "\n".join(lines) + "\n"})
            done = _run([str(GATE), "--base", "HEAD~1"], cwd=repo)
            _expect(name, done.returncode != 0, True, done.stdout.strip()[-120:])
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(repo: Path, message: str, email: str, files: dict[str, str]) -> str:
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    subprocess.run(
        ["git", "-c", f"user.name={email.split('@')[0]}", "-c", f"user.email={email}",
         "commit", "-qm", message],
        cwd=repo, check=True, capture_output=True,
    )
    return _git(repo, "rev-parse", "HEAD")


# (name, form body, the email that commits the form, which commit the form names, must refuse)
# "named" is a commit key: "head", "parent" or "grandparent" relative to the commit the form lands in.
FORM_CASES = [
    ("a clean form naming the first parent", CLEAN, REVIEWER_MAIL, "parent", False),
    ("a form naming the grandparent is a sign for an older commit", CLEAN, REVIEWER_MAIL, "grandparent", True),
    ("a bare '- [ ]' is still an unticked box", CLEAN.replace("- [x] checked", "- [ ]"), REVIEWER_MAIL, "parent", True),
    ("'- [ ]' with text is unticked", CLEAN.replace("- [x] checked", "- [ ] todo"), REVIEWER_MAIL, "parent", True),
    ("the author's initials are the author", CLEAN.replace("ERP standing reviewer (independent task agent)", "Y.M."), REVIEWER_MAIL, "parent", True),
    ("a fragment of the author's name is the author", CLEAN.replace("ERP standing reviewer (independent task agent)", "Builder"), REVIEWER_MAIL, "parent", True),
    ("the form committed by the author's own address", CLEAN, BUILDER_MAIL, "parent", True),
    ("the author signing in Arabic is the same address", CLEAN.replace("ERP standing reviewer (independent task agent)", "يوسف"), BUILDER_MAIL, "parent", True),
    ("no form at all", None, REVIEWER_MAIL, "parent", True),
]


def form_cases() -> None:
    print("review_form.py")
    for name, body, email, named, expect_refused in FORM_CASES:
        repo = Path(tempfile.mkdtemp(prefix="reviewform-"))
        try:
            _git(repo, "init", "-q")
            _commit(repo, "base", BUILDER_MAIL, {"a.txt": "one\n"})
            parent = _commit(repo, "work", BUILDER_MAIL, {"b.txt": "two\n"})
            tip = _commit(repo, "more work", BUILDER_MAIL, {"c.txt": "three\n"})
            # The form lands in a commit of its own, so its first parent is the tip above.
            target = {"head": tip, "parent": tip, "grandparent": parent}[named]
            if body is not None:
                stem = _git(repo, "rev-parse", "--short=12", target)
                _commit(repo, "review form", email, {f"docs/reviews/{stem}.md": body})
            head = _git(repo, "rev-parse", "HEAD")
            done = _run([str(FORM), "--head", head, "--author", AUTHOR], cwd=repo)
            _expect(name, done.returncode != 0, expect_refused, done.stdout.strip()[-120:])
        finally:
            shutil.rmtree(repo, ignore_errors=True)


# The workflow this repo actually uses: the reviewer's patch is applied with `git am`, so the head
# *is* the form commit. (name, who commits the form, who wrote the code, must refuse)
APPLIED_FORM_CASES = [
    ("a form applied at the tip, committed by the reviewer", REVIEWER_MAIL, BUILDER_MAIL, False),
    ("a form applied at the tip, committed by the branch author", BUILDER_MAIL, BUILDER_MAIL, True),
]


def applied_form_cases() -> None:
    print("review_form.py, the way a patch is applied")
    for name, form_email, code_email, expect_refused in APPLIED_FORM_CASES:
        repo = Path(tempfile.mkdtemp(prefix="reviewform-am-"))
        try:
            _git(repo, "init", "-q")
            _commit(repo, "base", BUILDER_MAIL, {"a.txt": "one\n"})
            tip = _commit(repo, "work", code_email, {"b.txt": "two\n"})
            stem = _git(repo, "rev-parse", "--short=12", tip)
            _commit(repo, "review form", form_email, {f"docs/reviews/{stem}.md": CLEAN})
            head = _git(repo, "rev-parse", "HEAD")
            done = _run([str(FORM), "--head", head], cwd=repo)
            _expect(name, done.returncode != 0, expect_refused, done.stdout.strip()[-120:])
        finally:
            shutil.rmtree(repo, ignore_errors=True)


# (name, where the form is committed, which commit it names, must refuse)
# The branch graph under every case: base -> side_work on `side`, and base -> main_work -> main_tip
# on `main`, then `side` merged into `main` with --no-ff. So the merge's parents are the last commit
# on main and the last commit on side, and main_work is one further back on main's own side.
MERGE_FORM_CASES = [
    ("a merge whose form names the first parent", "side", "main_tip", False),
    ("a merge whose form names the second parent", "main", "side", False),
    ("a merge whose form names the tip under the applied form", "side", "side", False),
    ("a merge whose form names an older commit on main", "main", "main_work", True),
]


def merge_form_cases() -> None:
    print("review_form.py, on a merge commit")
    for name, where, names, expect_refused in MERGE_FORM_CASES:
        repo = Path(tempfile.mkdtemp(prefix="reviewform-merge-"))
        try:
            _git(repo, "init", "-q")
            _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
            _commit(repo, "base", BUILDER_MAIL, {"a.txt": "one\n"})
            _git(repo, "checkout", "-q", "-b", "side")
            side = _commit(repo, "side work", BUILDER_MAIL, {"b.txt": "two\n"})
            _git(repo, "checkout", "-q", "main")
            main_work = _commit(repo, "main work", BUILDER_MAIL, {"c.txt": "three\n"})
            main_tip = _commit(repo, "more main work", BUILDER_MAIL, {"d.txt": "four\n"})
            target = {"side": side, "main_work": main_work, "main_tip": main_tip}[names]
            stem = _git(repo, "rev-parse", "--short=12", target)
            if where == "side":
                _git(repo, "checkout", "-q", "side")
            _commit(repo, "review form", REVIEWER_MAIL, {f"docs/reviews/{stem}.md": CLEAN})
            if where == "side":
                _git(repo, "checkout", "-q", "main")
            subprocess.run(
                ["git", "-c", "user.name=merger", "-c", f"user.email={BUILDER_MAIL}",
                 "merge", "--no-ff", "-q", "-m", "merge side", "side"],
                cwd=repo, check=True, capture_output=True,
            )
            merge = _git(repo, "rev-parse", "HEAD")
            parents = _git(repo, "rev-list", "--parents", "-n", "1", merge).split()
            assert len(parents) == 3, f"the case needs a real merge commit, got {parents}"
            done = _run([str(FORM), "--head", merge, "--author", AUTHOR], cwd=repo)
            _expect(name, done.returncode != 0, expect_refused, done.stdout.strip()[-120:])
        finally:
            shutil.rmtree(repo, ignore_errors=True)


def main() -> int:
    skip_gate_cases()
    form_cases()
    applied_form_cases()
    merge_form_cases()
    if FAILURES:
        print(f"\n{len(FAILURES)} case(s) did not behave: {', '.join(FAILURES)}")
        return 1
    print("\nevery case behaves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
