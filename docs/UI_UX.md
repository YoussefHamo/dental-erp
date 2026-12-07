# UI/UX Design System Rules

The visual language of the Dental ERP. These rules make a screen feel designed rather
than assembled. The brand inputs already decided by the owner: deep teal `#013334`
on mint `#CEFFFF`, a liquid-glass button treatment, Arabic-first with full RTL.
Everything else here is engineering of those inputs; open product questions (what a
screen shows, which actions exist) defer to the Notion spec.

## 1. Design tokens

All values are CSS custom properties in `src/design-system/tokens.css`. Components
reference tokens only; raw hex/px values in component CSS are a review failure.

### 1.1 Color

| Token | Value | Use |
| --- | --- | --- |
| `--color-brand-deep` | `#013334` | Primary text on light, primary surfaces, brand anchor |
| `--color-brand-mint` | `#CEFFFF` | App background family, tinted surfaces |
| `--color-surface-1` | derived: near-white with mint tint (e.g. `#F4FEFE`) | Cards, panels |
| `--color-surface-2` | derived: slightly deeper mint tint (e.g. `#E2FBFB`) | Inset areas, table stripes |
| `--color-text-primary` | `#013334` | Body text on light surfaces |
| `--color-text-secondary` | derived teal gray, must pass 4.5:1 on surface-1 | Captions, meta |
| `--color-accent` | derived mid-teal for interactive elements | Links, selected states |
| `--color-success` / `--color-warning` / `--color-danger` | chosen once, AA-checked on surface-1 | Status semantics only, never decoration |
| `--color-focus-ring` | high-contrast ring visible on both mint and deep teal | Focus indication |

Derivation rule: derived tokens are computed once (with contrast checked, see 4),
written into `tokens.css` with the computed value and a comment naming the check.
Nobody eyeballs a new shade in a component.

Semantics: `--color-danger` appears only where something is destructive or wrong
(refund, reversal, delete). Success/warning/danger colors are never used as brand
decoration.

### 1.2 Spacing and radius

- 4 px base scale: `--space-1..12` = 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96 px.
  Layout uses scale values only.
- Radius: `--radius-sm` 6, `--radius-md` 10, `--radius-lg` 16. Cards md, buttons md,
  modals lg. Corners are consistent across the app; a new radius is a new token.
- Density: this is a work tool used all day at reception. Default density is
  comfortable but compact (table row ~40px, form field ~40px). No sprawling
  marketing-style whitespace inside workflows.

### 1.3 Typography

- Arabic-first: primary family with excellent Arabic glyphs and matching Latin (e.g.
  IBM Plex Sans Arabic or Noto Kufi Arabic; choose one at bootstrap, record it here).
  Do not pair a Latin font with a fallback Arabic font - shaping and weight will
  mismatch.
- Scale (rem): 12 caption, 14 body-small, 16 body, 18 subtitle, 22 title, 28 page
  title. Weights: 400/500/700 only.
- Numerals: Western Arabic numerals (0-9) for all amounts, phone numbers, dates, and
  clinical values everywhere, in both locales - reception staff read mixed content;
  this is a deliberate rule. Eastern Arabic numerals only if the spec asks.
- Line height: 1.4-1.6 for Arabic body text (Arabic diacritics clip at 1.2); never
  truncate Arabic text with fixed-height containers.

### 1.4 Motion

- Durations: 120-200 ms for micro (hover, press), 200-300 ms for overlays. Nothing
  longer than 300 ms except page transitions.
- Easing: standard ease-out for entrances, ease-in for exits. No bounce/spring in a
  clinical work tool.
- `prefers-reduced-motion`: all non-essential animation collapses to opacity fades.
  This is mandatory, and the glass treatment's animated highlights must disable
  under it.
- Nothing moves constantly. No ambient loops on data screens.

## 2. Layout system

- App shell: right-side (RTL-first) primary navigation, top bar with branch switcher,
  user, and global search. Navigation labels come from i18n, icons are
  direction-neutral or mirrored (see `skills/arabic-rtl-ui.md`).
- Content grid: 12-col, 24 px gutters, max content width 1440 px; forms read in a
  single column unless fields are genuinely paired (first/last name).
- Print layouts (A4/A5 invoices, prescriptions; thermal receipts) are separate
  templates, not shrunken screen CSS (ARCHITECTURE.md section 8).
- A branch pick a screen makes is remembered for that screen and belongs to the branch
  it was made in: switching the branch in the top bar ends it, and it never carries to
  another branch.

## 3. Component inventory

Build once in `src/design-system/`, use everywhere. A screen that needs a variant not
in the system extends the system; it does not fork a one-off.

Core: Button (primary / glass / ghost / danger), IconButton, Input, Select,
Combobox (patient/doctor search), DatePicker (branch-timezone aware), TimeSlotPicker,
DataTable (sort, filter, paginate, virtualized), Card, Modal, Drawer, Toast, Tabs,
Badge/StatusPill (invoice states, appointment states, stock alerts), EmptyState,
Skeleton, FormField (label + control + error), SearchInput, Avatar, FileUpload
(x-ray/prescription), AuditTrailTimeline, PrintButton.

Domain components (in feature folders, from the primitives): PatientCard,
AppointmentCalendar, OdontogramCanvas, InvoiceSummary, StockLevelIndicator,
ReceiptPreview.

## 4. Liquid glass buttons - treatment and accessibility limits

The glass treatment is the brand's signature on **primary actions only**: the main
button of a screen (Book, Save, Pay). Applying it to every button makes none of them
read as primary and wrecks contrast.

Recipe (tokens, not literals):
- Background: translucent `--color-brand-deep` at ~70-85% over a mint surface with
  `backdrop-filter: blur()` and a 1 px inner highlight border; subtle top gradient.
- Label: mint/white text on the deep teal glass - the effective contrast is computed
  against the **worst-case backdrop** (lightest surface it can sit on), and must pass
  4.5:1. If it does not on a given surface, the glass falls back to solid
  `--color-brand-deep` on that surface. The fallback is automatic via a
  `.on-light`/`.on-tinted` modifier, never a judgment per screen.
- `backdrop-filter` unsupported or reduced-motion: solid fallback, no blur.
- Focus: the token focus ring outside the glass, never inset-glow-only focus.
- Disabled: glass collapses to flat disabled styling (no translucency, 40% opacity
  text); a translucent disabled button reads as active.
- One glass-primary per view. Secondary actions use ghost or solid secondary styles.

### 4.1 The one glass reading surface: the notice card

Glass stays on primary actions, with this single named exception. الإشعارات is a list a person
reads, and the owner asked for the Liquid Glass look there. The cards are a *reading* surface, not
a control: a mostly opaque fill over an ambient ground, a rim light and a 12 px blur, with text
that never sits on a moving backdrop. No glass control is drawn inside a card (a glass button
inside a glass card is glass on glass), so the only glass button on that screen is
تعليم الكل كمقروء in the page head.

Contrast, measured by the standing reviewer on the fill over the darkest ground stop:

| Surface | Primary text | Muted text |
| --- | --- | --- |
| Read card | 6.71:1 | 5.23:1 |
| Unread card | 13.42:1 | 5.54:1 |
| Solid fallback (no `backdrop-filter`) | 7.15:1 | 5.58:1 |
| Solid fallback, unread | 13.78:1 | 5.70:1 |

Fallbacks are automatic, never a judgement per screen: `@supports not (backdrop-filter)`,
`prefers-reduced-transparency: reduce`, `prefers-reduced-motion: reduce` and `forced-colors: active`
each drop the blur, and forced colors also takes `Canvas` as the card fill so a dark theme cannot
leave light text on a light card. A second reading surface needs its own row in this table before
it ships.

## 5. Arabic and RTL rules

Full rules live in `skills/arabic-rtl-ui.md`. The load-bearing ones:

- `<html dir="rtl" lang="ar">` by default. Layout is authored with logical properties
  (`margin-inline-start`, `padding-inline-end`, `inset-inline-*`). Physical
  `left/right` properties are a review failure outside a documented exception.
- Mirroring: directional icons (back, next, chevrons, arrows) mirror in RTL;
  non-directional icons (tooth, calendar, printer) do not. Text and numbers keep
  their internal LTR order (`unicode-bidi` care for phone numbers and codes).
- Forms, tables, and timelines read right-to-left; the branch switcher, breadcrumbs,
  and wizards reverse direction accordingly.
- Test every screen at Arabic text length: Arabic strings routinely run 20-30%
  longer or shorter than English placeholders; layouts must flex, not clip.

## 6. Screen quality bar - the "senior, not template" checklist

Before any screen is called done, it passes every item:

1. **Hierarchy**: one obvious primary action; the eye lands on the screen's purpose
   first. If everything shouts, nothing does.
2. **Density with air**: compact rows but consistent internal padding; no text
   touching card edges; related fields visually grouped.
3. **States**: loading, empty, error, loaded all designed (FRONTEND_STANDARDS.md
   section 6) and seen in the browser, not assumed.
4. **Status language**: invoice/appointment/stock states use the shared StatusPill
   with the same color semantics everywhere; no invented per-screen colors.
5. **Alignment**: columns align across cards on the same screen; table numbers
   right-align (tabular figures), money formatted identically everywhere
   (`formatEgp` in `features/billing/money.ts`, never per-component).
6. **RTL proof**: browser screenshot in Arabic attached to the PR; mirrored icons
   verified; no clipped Arabic diacritics.
7. **Focus tour**: keyboard through the screen shows a visible focus state at every
   stop and never loses focus into nowhere.
8. **Contrast**: every text/surface pair from the token table, checked (AA).
9. **Print**: anything the spec prints (invoice, prescription, receipt) previews in
   its print template, not just on screen.
10. **No template tells**: no default-library look (unstyled MUI/antd skins), no
    emoji as icons, no lorem ipsum, no dead buttons that "will work later" without a
    disabled state and a tooltip saying so.

## 7. Error visibility

Youssef, 6 Dec 2026, after a save failed and the dialog showed him nothing: an error must appear
where the person is looking, next to the action that failed, and it must never be replaced by an
empty state.

1. **In a dialog**, the failure renders in `.dlg__foot`, directly above the action bar, and takes
   the focus (`tabIndex={-1}` plus `focus()`). The body scrolls; the head and the foot do not, so a
   message at the top of a long body is a message nobody reads.
2. **On a page**, use `LoadError` (`design-system/LoadError.tsx`), which every list screen already shares: the Arabic line
   plus إعادة المحاولة, at the top of the card. Never draw an empty state while a load failed: wrap
   it in `EmptyState` (`design-system/EmptyState.tsx`) with `failed={...}`, which refuses to render.
3. **A list that failed is not an empty list.** "مفيش حاجة" is a claim a screen may only make when
   it knows.
4. **Stale but useful screens** (the notification list) keep their data and add a quiet line that
   the refresh failed, rather than replacing content with an error card.

Testing an error surface:

- `test/error-visibility.ts` exports `expectErrorBesideAction(alert)`. In a dialog it asserts the
  alert is in the foot and not in the body; on a page it asserts it is not inside `.lines-scroll`.
- The pixel half belongs to the browser probe: load the screen with its requests failing, at
  1280x720 and at 390 wide, and check the message's rect is inside the window. A test that only
  asserts the string is in the DOM is not evidence: that is how the booking dialog shipped green
  while the person at the desk could see no reason at all.
