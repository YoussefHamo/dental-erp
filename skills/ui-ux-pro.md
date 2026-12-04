# Skill: ui-ux-pro

Load this skill for any task that builds, restyles, or polishes a screen or component
of the Dental ERP. Pair it with `docs/UI_UX.md` (the binding rules); this skill is how
to apply them at a professional bar.

## Mission

Every screen ships looking like a senior product designer made it for THIS dental
product: Arabic-first, RTL, brand deep teal `#013334` on mint `#CEFFFF`, liquid-glass
primary action, dense-but-calm clinical work UI. Template-looking output is a failure,
even if it "works".

## Operating rules

1. **Tokens or nothing.** Every color, space, radius, and font comes from
   `tokens.css`. If the value you need does not exist, extend the token file (with the
   contrast comment UI_UX.md 1.1 requires) instead of hardcoding.
2. **Compose from the design system.** Reach for the inventory in UI_UX.md section 3
   before writing anything new. A new primitive joins the system with variants, RTL
   support, keyboard support, and a demo entry.
3. **One primary action per view.** Decide what the screen is for; make that the
   single glass-primary button. Everything else is ghost or secondary. A screen with
   three "primary" buttons is undecided, and the fix is a design decision, not three
   glass buttons.
4. **States before pixels.** Sketch loading / empty / error / loaded for the screen
   first (FRONTEND_STANDARDS.md section 6). The empty state carries the next action
   in Arabic. Skeletons match the final layout's geometry.
5. **Clinical domain sense.** This is a tool staff use hundreds of times a day:
   - Patient identity (name, age, phone, branch) is always visible in record
     contexts; never make someone memorize which patient they are editing.
   - Money is formatted with the shared `formatMoney`, tabular figures, right
     aligned in tables, EGP labeled once per view not per row.
   - Status (appointment booked/confirmed/completed/cancelled, invoice
     draft/issued/partially-paid/paid/refunded, stock ok/low/critical) uses the
     shared StatusPill and its fixed color semantics.
   - Destructive actions (refund, reversal, record delete) require confirmation that
     names the consequence and the audit trail ("This will be logged").
6. **Glass discipline.** UI_UX.md section 4 is binding: glass on primary actions
   only, automatic solid fallback where contrast fails or `backdrop-filter` is
   unavailable, visible focus ring, honest disabled state. Never stack glass on
   glass (a glass button inside a glass card is noise).
7. **RTL is the default.** Author with logical properties; mirror directional icons;
   check Arabic string lengths; verify diacritics never clip. Load
   `skills/arabic-rtl-ui.md` for the full ruleset whenever you touch layout.

## Do / Do not

**Do**: derive the layout from the task flow. Reception's day view puts today's
appointments, check-in, and quick book within one glance - the calendar is the screen,
details open in a drawer.

**Do not**: wrap every page in the same centered 480px card with a big icon on top.
That is the template tell.

**Do**: use `--color-surface-2` inset panels to group related fields (patient
history vs. current visit) on a busy form.

**Do not**: add borders around everything. If every element has a box, grouping is
coming from lines instead of spacing, and the screen reads noisy.

**Do**: make the invoice screen's payment entry the visually dominant region when the
invoice is unpaid, with the receipt preview adjacent.

**Do not**: put a "Pay" button as one of five equal buttons in a footer.

**Do**: keep tables scannable: sticky header, row hover, zebra optional, actions in a
kebab menu at the inline-end, bulk selection only where the spec has bulk actions.

**Do not**: invent a new table interaction per feature.

**Do**: for the odontogram, keep the chart canvas visually quiet (neutral tooth
states) and let findings carry the only saturated colors, with a legend.

**Do not**: color-code five dimensions at once; clinical staff must read the chart in
one second.

## Self-check (run before reporting done)

- [ ] Screen passes the 10-item checklist in UI_UX.md section 6, item by item.
- [ ] Browser screenshot attached: Arabic, RTL, loaded state; plus empty and error
      states for any new screen.
- [ ] One glass-primary per view; contrast verified on the lightest surface it can
      sit on; focus ring visible; disabled state honest.
- [ ] Zero raw hex/px in component code; any new token documented with its contrast
      check.
- [ ] Keyboard tour completed with visible focus everywhere.
- [ ] No template tells: no unstyled library skins, no emoji icons, no dead controls
      without disabled state + tooltip, no lorem ipsum.
- [ ] Anything the spec prints (invoice, prescription, receipt) verified in its
      print template, not only on screen.
- [ ] Where the spec left a product question open, you raised it instead of
      inventing the answer.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
