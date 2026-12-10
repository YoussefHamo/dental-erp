# GEMINI.md

This file exists so Gemini-based tools find the same rules as every other agent. `AGENTS.md` is the
full version; read it, then `CLAUDE.md` and `docs/PROJECT-STATE.md`.

The short form, which is not negotiable:

- **No secrets in any file, ever.** No password, token, API key, connection string or vault link in
  code, tests, fixtures, docs, screenshots or commit messages. The repository is public.
- **No money behaviour changes on your own reading.** `docs/MONEY-RULES.md` is binding and changes
  only on the owner's words.
- **No merge and no deploy.** Work on a branch and hand it over. No agent touches a live service or
  the production database.
- **Nothing lands without the reviewer's form** at `docs/reviews/<sha>.md`, signed by someone who is
  not the author. `scripts/ci/review_form.py --head <sha>` enforces it.
- **Synthetic data only.** No real patient data until the owner says the system is complete.
- **Never rewrite a signed commit.** No amend, rebase or force-push of it.
- **Appearance and layout work is postponed** by the owner until he has tried the app; a functional
  fix that needs a layout change says why first.

Read `docs/PROJECT-STATE.md` for what the system is, what has landed, and what is still open.
