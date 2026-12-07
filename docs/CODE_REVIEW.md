# Code Review

Run before every merge, by a human or an agent. Reviewer fills every line; "N/A" needs
a reason. An item that fails blocks the merge until fixed or explicitly accepted by the
owner in writing.

## 1. Correctness

- [ ] The change does what the task/spec says, and nothing outside it.
- [ ] Every write goes through a service function; views are thin.
- [ ] Multi-row writes are inside `transaction.atomic()`.
- [ ] Invariants hold under concurrency: DB constraints for uniqueness,
      `select_for_update` for money/stock rows.
- [ ] Money: whole piasters everywhere (`BigIntegerField`, suffix `_pt`), no float
      on any path; totals recomputed in the service, not trusted from the client.
- [ ] State transitions (invoice, appointment, lab order, stock movement) follow the
      state machine; illegal transitions raise domain errors with stable codes.
- [ ] Soft delete only; audit fields set from the acting user, not the payload.
- [ ] Errors use the API error shape; no swallowed exceptions; no leaked tracebacks.
- [ ] Frontend: zod schema mirrors the serializer; server `field_errors` map onto
      fields; double-submit impossible.
- [ ] Tests cover the new behavior and the failure modes (TESTING.md section 2).

## 2. Security

- [ ] Permission class on every new/changed endpoint (role check + branch scope).
- [ ] IDOR test added/passes: cross-branch access returns 404.
- [ ] Role matrix updated if roles changed; warehouse role sees no prices/profit.
- [ ] No raw SQL (`RawSQL`, `extra()`, cursors) - ORM only.
- [ ] No `dangerouslySetInnerHTML` without sanitization + a comment citing
      SECURITY.md section 5.
- [ ] Uploads: magic-byte validation, size limit, authenticated+scoped download.
- [ ] Sensitive actions (discount, refund, reversal, record edit, settings change)
      write audit rows with reason.
- [ ] No secrets, tokens, or PII in logs, comments, test fixtures, or screenshots.
- [ ] Rate limiting considered on new public-facing or auth endpoints.
- [ ] Dependencies changed? Lockfiles updated with hashes; audit clean.

## 3. Performance

- [ ] No N+1: `select_related`/`prefetch_related` verified; query-count test on new
      list endpoints.
- [ ] New filters/orders have indexes; migrations include them.
- [ ] Lists paginate; no unbounded serialization.
- [ ] Exports/heavy reports run as background jobs, not in-request.
- [ ] Frontend: feature code-split; no bundle budget regression unexplained; lists
      virtualized beyond ~100 rows; no optimistic UI on money/stock/medical edits.

## 4. Readability and fit

- [ ] Follows the folder and naming conventions (ARCHITECTURE.md sections 3, 5).
- [ ] A developer cold to the module can follow the request path: view -> serializer
      -> service -> model. If not, the structure is wrong, not the reader.
- [ ] Names say what things are (no `data`, `tmp`, `handleIt`); domain terms match
      the spec's vocabulary.
- [ ] Comments explain *why*, not what; non-obvious decisions cite the spec or the
      standards doc section.
- [ ] No dead code, no commented-out blocks, no TODO without an owner and a spec
      reference.
- [ ] UI changes pass the UI_UX.md section 6 checklist; Arabic RTL screenshot in the
      PR for any screen change.
- [ ] Migrations minimal and reversible where data moves.

## 5. Reviewer sign-off

A green run is a fact about the run, not a review. CI can prove a lint is clean, a suite is green,
a skip has a reason and a form is filled; it cannot prove the boxes above are true. Nothing in this
section is implied by a green run, and a green run is never evidence that a review happened.

- Reviewer (name or agent id):
- Scope reviewed (files/modules):
- CI covered (what the run proved: lint, the suite, the gates):
- Ran by hand (what no run proves: the mutation, the money path, the render):
- Items failed and how resolved:
- Residual risks accepted (needs owner sign-off):

## 6. Rules layer checked

- Skills checked against (the six in `skills/`; name each that applied, and what it required here):
