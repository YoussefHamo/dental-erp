# Agent tooling: senior-coding skill packs

Source: an Instagram reel sent by the owner listing six Claude Code skill packs.
Four were identified and verified on GitHub on 2026-12-04. Stars are live counts at
that date. Install commands are copied from each repo's README.

Install these in Claude Code on the developer machine. Do not install packs that
overlap in the same project twice. The binding project rules stay in `CLAUDE.md`;
a pack never overrides them.

| Pack | Repo | Stars | Install (Claude Code) | Use it when |
| --- | --- | --- | --- | --- |
| Karpathy Skills | https://github.com/forrestchang/andrej-karpathy-skills | 238,332 | `/plugin marketplace add forrestchang/andrej-karpathy-skills` then `/plugin install andrej-karpathy-skills@karpathy-skills` | Always on: it is a single CLAUDE.md (Think Before Coding, Simplicity First, Surgical Changes, Goal-Driven Execution). |
| mattpocock/skills | https://github.com/mattpocock/skills | 338,697 | `claude plugin install mattpocock-skills@claude-plugins-official` (or `npx skills@latest add mattpocock/skills -a <agent>`) | A feature or design is vague: run `/grill-me` or `/grill-with-docs` so the agent asks detailed questions before building. |
| addyosmani/agent-skills | https://github.com/addyosmani/agent-skills | 122,454 | `/plugin marketplace add addyosmani/agent-skills` then `/plugin install agent-skills@addy-agent-skills` (or `npx skills add addyosmani/agent-skills`) | Running a phase: `/spec`, `/plan`, `/build`, `/test`, `/constraints`, `/review`, `/ship` with small atomic tasks where tests are proof. |
| obra/superpowers | https://github.com/obra/superpowers | 332,378 | `/plugin install superpowers@claude-plugins-official` (or `/plugin marketplace add obra/superpowers-marketplace` then `/plugin install superpowers@superpowers-marketplace`) | Building a feature end to end: brainstorming, writing and executing plans, TDD, systematic-debugging, receiving-code-review. |

Notes:
- The Karpathy repo page currently shows its title as `multica-ai/andrej-karpathy-skills`
  while the URL and install commands use `forrestchang/`. The README commands above
  resolve from the forrestchang path; recheck if the install fails.
- If `/plugin marketplace add` fails with an SSH error, use the full HTTPS URL
  (`https://github.com/<owner>/<repo>.git`).
- Overlap: Karpathy and addyosmani both cover small steps and verification; superpowers
  and mattpocock both cover interviewing before building. Pick one interviewer per task.

## Listed in the reel but not identified

Two more packs were listed and are not visible in the video, so they are not named
here and nothing was installed for them:

1. A pack about choosing the simplest solution and writing less than half the code.
2. A pack that bundles skills, memory and a security scan.

Ask the owner for the names or a clearer copy of the reel. Do not guess.
