# AGENTS.md

Any coding agent working in this repository starts here.

1. Read `CLAUDE.md` (the binding project rules) and `docs/PROJECT-STATE.md` (what the system is,
   what has landed, what is open, and the working rules). Then the standards doc for the layer you
   are touching, and `docs/MONEY-RULES.md` before anything that touches money.

## Never

- **Never write a secret into any file.** No password, token, API key, connection string or vault
  link, in code, tests, fixtures, docs, screenshots or a commit message. The repository is public.
  Secrets are environment variables on the host.
- **Never change money behaviour on your own reading.** `docs/MONEY-RULES.md` is binding; changing it
  needs the owner's own words. A rule you cannot find there is a question, not a licence.
- **Never merge and never deploy.** No agent touches a live service or the production database.
  Deploying is the owner's step.
- **Never push to `main`.** Work on a branch, one logical change per commit.
- **Never rewrite a signed commit.** No amend, rebase or force-push of a commit the reviewer signed.
- **Never add real patient data.** Synthetic data only, marked `DEMO`.
- **Never report work as done on your own word.** The reviewer signs; the owner decides.

## Always

- Run the tests and read the output. A green run is a fact about the run, not a review.
- Leave a test behind for any logic with a branch, loop, parser, money or permission, and check that
  the test fails when its guard is removed.
- Report what you ran and what you did not run.
- Record a durable decision in `docs/`, not in a chat message.
- Work in the existing shape: view -> permission -> serializer -> one service call -> serializer, with
  logic in `services/` and reads in `selectors/`.

## The gate

Nothing lands on `main` without a filled review form at `docs/reviews/<sha>.md`, signed by someone
other than the author and sharing no identity with them. `scripts/ci/review_form.py --head <sha>`
enforces it in CI, and `docs/CODE_REVIEW.md` is the form. Appearance and layout work is postponed by
the owner until he has tried the app; a functional fix that needs a layout change says why first.
