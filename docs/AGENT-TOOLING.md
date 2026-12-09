# Agent tooling: senior-coding skill packs

Source: an Instagram reel sent by the owner listing six Claude Code skill packs.
The reel's terminal shows `/plugin Installed (6)`: andrej-karpathy-skills, ponytail,
mattpocock-skills, agent-skills, ecc, superpowers. All six were verified on GitHub on
2026-12-04. Stars are live counts at
that date. Install commands are copied from each repo's README.

The seventh row came from a second reel the owner sent on 2026-12-08. It was verified
on GitHub that day and its star count is a live count at that date.

Install these in Claude Code on the developer machine. Do not install packs that
overlap in the same project twice. The binding project rules stay in `CLAUDE.md`;
a pack never overrides them.

| Pack | Repo | Stars | Install (Claude Code) | Use it when |
| --- | --- | --- | --- | --- |
| Karpathy Skills | https://github.com/forrestchang/andrej-karpathy-skills | 238,332 | `/plugin marketplace add forrestchang/andrej-karpathy-skills` then `/plugin install andrej-karpathy-skills@karpathy-skills` | Always on: it is a single CLAUDE.md (Think Before Coding, Simplicity First, Surgical Changes, Goal-Driven Execution). |
| mattpocock/skills | https://github.com/mattpocock/skills | 338,697 | `claude plugin install mattpocock-skills@claude-plugins-official` (or `npx skills@latest add mattpocock/skills -a <agent>`) | A feature or design is vague: run `/grill-me` or `/grill-with-docs` so the agent asks detailed questions before building. |
| addyosmani/agent-skills | https://github.com/addyosmani/agent-skills | 122,454 | `/plugin marketplace add addyosmani/agent-skills` then `/plugin install agent-skills@addy-agent-skills` (or `npx skills add addyosmani/agent-skills`) | Running a phase: `/spec`, `/plan`, `/build`, `/test`, `/constraints`, `/review`, `/ship` with small atomic tasks where tests are proof. |
| obra/superpowers | https://github.com/obra/superpowers | 332,378 | `/plugin install superpowers@claude-plugins-official` (or `/plugin marketplace add obra/superpowers-marketplace` then `/plugin install superpowers@superpowers-marketplace`) | Building a feature end to end: brainstorming, writing and executing plans, TDD, systematic-debugging, receiving-code-review. |
| Ponytail | https://github.com/DietrichGebert/ponytail | 204,344 | `/plugin marketplace add DietrichGebert/ponytail` then `/plugin install ponytail@ponytail` | You want the simplest, shortest solution (YAGNI, reuse existing code); `/ponytail-review` reviews a diff for bugs, security, missing tests and what to cut. The repo's own benchmark claims about 53% less code. |
| ECC (Everything Claude Code) | https://github.com/affaan-m/ECC | 315,974 | `/plugin marketplace add https://github.com/affaan-m/ECC` then `/plugin install ecc@ecc` | You want skills, hooks, memory and a security scan in one package (`/security-scan`, AgentShield). Large (72 agents, 328 skills): enable selectively. |
| Cloudflare security-audit | https://github.com/cloudflare/security-audit-skill | 83,232 | `npx skills add https://github.com/cloudflare/security-audit-skill --skill security-audit` (add `--global` for a user-level install) | You asked to audit or pen-test a codebase: six phases (reconnaissance, coverage-led hunting, candidate validation, structured findings, independent verification, report), and every finding is checked by an agent that did not find it. A security question or a focused review runs in guidance mode only. |

Notes:
- The Karpathy repo page currently shows its title as `multica-ai/andrej-karpathy-skills`
  while the URL and install commands use `forrestchang/`. The README commands above
  resolve from the forrestchang path; recheck if the install fails.
- If `/plugin marketplace add` fails with an SSH error, use the full HTTPS URL
  (`https://github.com/<owner>/<repo>.git`).
- Overlap: Karpathy and addyosmani both cover small steps and verification; superpowers
  and mattpocock both cover interviewing before building. Pick one interviewer per task.

## Ponytail and ECC notes

- ECC was renamed from `affaan-m/everything-claude-code`; the plugin id is now
  `ecc@ecc`. Install only from github.com/affaan-m/ECC, npm `ecc-universal` /
  `ecc-agentshield`, or `ecc.tools`; the README warns about unofficial mirrors.
- ECC is heavy and ships hooks. Do not stack a manual install on the plugin. Review
  hooks and permissions before enabling on this repo (it touches patient data).
- Ponytail never cuts validation, error handling, security or accessibility, which
  matches our rules. The 53% figure is the repo's own benchmark, not independent.
- Overlap: Ponytail, Karpathy and addyosmani all push minimal code; run one at a time
  per task. CLAUDE.md rules win over any pack.

## Cloudflare security-audit notes

- Installs through the Skills CLI, not a Claude Code plugin marketplace: the repo ships
  no marketplace manifest, only `skills/security-audit/` and a README. `--global`
  installs it for the user instead of the project.
- Needs Node.js for its two validators (`validate-findings.cjs`,
  `validate-coverage-ledger.cjs`), and an OS-enforced sandbox to run any target code.
  Without that sandbox it keeps the lead as `needs_validation` and executes nothing.
- Overlap: ECC ships `/security-scan` and our `skills/security-hardening.md` covers the
  same ground; run one per task. It is a review workflow, not a replacement for security
  testing or human review. CLAUDE.md rules win over any pack.
