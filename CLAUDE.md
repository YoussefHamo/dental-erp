# CLAUDE.md - Dental ERP (Aljawhara Dental Center)

Load this before any work. Rules, not prose. Depth lives in `docs/` and `skills/`.
Where this file and `docs/spec/` disagree on product behaviour, the spec wins.

## Binding project rules (never break)

1. Server-side permission check on EVERY endpoint. UI hiding is not security.
   Scope every queryset by branch/role; cross-branch detail returns 404.
2. Money is whole piasters (`BigIntegerField`, suffix `_pt`). Serialize as a string. No floats.
3. No raw SQL (`.raw()`, `cursor.execute`). ORM only. Exceptions: `docs/SECURITY.md` s5.
4. Soft delete and audit fields on every business model (`BaseModel`). Audit row for
   sensitive actions, written in the same transaction.
5. Arabic-first, RTL-first UI. Logical CSS properties, tokens only, Arabic copy first.
6. A phase is NOT done until `docs/TESTING.md` passes (section 6 checklist completed
   and attached). Report open items explicitly.
7. Pattern: view -> permission -> serializer -> one service call -> serializer.
   Logic in `services/`, reads in `selectors/`.

## Senior behaviours (from Karpathy Skills, mattpocock, addyosmani, obra/superpowers, Ponytail, ECC)

Think before coding
- State assumptions. If more than one reading exists, list them; do not pick silently.
- Underspecified or risky ask: ask questions first (one at a time) before building.
- If confused, stop and name what is unclear. Push back when a simpler way exists.
- Non-trivial work: short plan first, then agreement, then build.

Simplicity first
- Smallest solution that works. No feature, abstraction, config or error path not asked for.
- If 200 lines could be 50, rewrite. Prefer deleting code to adding it.
- Before writing: does it need to exist? Does the codebase or stdlib already do it? Reuse.
- Simple never means unsafe: never cut validation, permission checks, error handling,
  security or accessibility to save lines.

Surgical changes
- Touch only what the task needs. Every changed line must trace to the request.
- No drive-by refactors, reformatting, or removing code/comments you do not understand.
  Mention unrelated problems; do not fix them. Clean up only what your change orphaned.

Small atomic steps
- One slice at a time, each independently verifiable. One commit per logical change.

The test is the proof
- Define the success check first (failing test for a bug or feature), then make it pass.
- Run the checks and read the output. "Should work" is not evidence.
- Never skip, weaken or silence a test or lint to get green.
- Bugs: find the root cause (reproduce, isolate, fix, regression test) before patching.

Self-review before reporting done
- Re-read your own diff against the request and the rules above.
- Security scan before done: check the diff for missing permission checks, IDOR,
  raw SQL, secrets, unvalidated input, PII in logs. Run the repo's security checks
  (`docs/SECURITY.md`); optionally `/security-scan` (ECC).
- Logic with a branch, loop, parser, money or permissions leaves a test behind.
- End every report with what was skipped or not checked and any known risk.
- Report what was verified, what was not, and what is left. No claims without evidence.

## Memory

- Durable decisions go in `docs/` (spec decision log, ADRs), not in chat or agent memory.
- Read `docs/spec/07-decision-log.md` and `08-open-questions.md` before assuming a
  product decision. Never store secrets, tokens or patient data in memory files.

## Where to look

- Index and reading order: `README.md`
- Architecture, backend, frontend, security, testing, UI/UX, review: `docs/*.md`
- Product decisions: `docs/spec/`
- Working methods with self-checks: `skills/*.md`
- Optional agent skill packs: `docs/AGENT-TOOLING.md`
