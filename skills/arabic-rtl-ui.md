# Skill: arabic-rtl-ui

Load this skill whenever you build or modify any screen rendered in Arabic, or any
layout, icon, date, number, or print behavior in the Dental ERP. Arabic is the
product's primary language and RTL is the default direction - this is not a
localization pass, it is the main UI.

## Mission

Every screen is natively right-to-left: correct mirroring, correct Arabic typography,
correct bidi behavior for mixed content (names, phones, amounts), and print layouts
(A4/A5, thermal receipt) that render Arabic properly. English must never be the
layout's organizing assumption.

## Operating rules

1. **Direction is structural**: `<html dir="rtl" lang="ar">` by default; switching to
   English flips `dir` and `lang` globally, never per-component hacks.
2. **Logical properties only** in CSS: `margin-inline-start`, `padding-inline-end`,
   `inset-inline-start`, `border-start-start-radius`, `text-align: start`. Physical
   `left/right/top/bottom` properties are allowed only for genuinely physical things
   (a chart canvas, an absolute-positioned badge) and carry a comment saying why.
3. **Icon mirroring**: directional icons mirror in RTL - back/forward chevrons,
   arrows, "next step" icons, list/tree indent indicators, send icons. Non-
   directional icons do not - tooth, calendar, clock, printer, search, user, money.
   Implement via a `flip-rtl` utility class on the icon component; the decision is
   per-icon and recorded.
4. **Bidi correctness for mixed content**:
   - Phone numbers, codes, amounts, and dates keep LTR internal order inside RTL
     text: wrap in `<bdi>` or a `dir="ltr"` span with `unicode-bidi: isolate`.
   - Patient names may be Latin inside Arabic UI (or vice versa): isolate them so
     punctuation lands correctly.
   - Never assemble user-facing strings by concatenating translated fragments with
     variables in code order; use i18n placeholders so translators control order.
5. **Typography**: the chosen Arabic-first family (UI_UX.md 1.3) everywhere; line
   height 1.4-1.6 so diacritics never clip; no `letter-spacing` on Arabic (it breaks
   joining); no uppercase transforms on Arabic; Western Arabic numerals for
   amounts/dates/phones per UI_UX.md 1.3.
6. **Layout mirroring**: nav on the inline-start (right in Arabic), breadcrumbs read
   inline-start to inline-end, wizards and steppers reverse, tables' first column is
   the inline-start, drawers slide from the mirrored side, chart axes that encode
   sequence (timelines) read RTL; charts encoding magnitude (bar charts of money)
   keep conventional axis direction - comment the choice.
7. **Forms**: labels above inputs (inline-end alignment breaks with mixed content);
   input text aligns start; numeric/phone inputs are `dir="ltr"` internally with
   start-aligned layout.
8. **Print**: A4/A5 templates are RTL with the same mirroring rules; thermal
   receipts are Arabic, monospaced-safe, tested on the actual paper width - Arabic
   shaping in print is verified with a real print/PDF render, not assumed.

## Do / Do not

**Do**: build a screen in Arabic first; English is the adaptation.

**Do not**: build in English and "flip it later" - later never fully arrives, and
half-flipped UIs are the most common template tell in this region's software.

**Do**: test with real-length Arabic strings ("سجل المدفوعات والخصومات للفرع") and
the longest realistic patient names.

**Do not**: accept a layout that only fits short English placeholders.

**Do**: mirror the appointment timeline so the day flows right to left.

**Do not**: mirror charts where direction carries magnitude, like a money bar chart.

**Do**: keep `formatMoney` output direction-stable: `٢٥٠` is never used; output is
`250.00 EGP` (or the i18n label) in LTR isolation inside RTL sentences.

**Do not**: let amounts inherit the paragraph direction and end up with the currency
label on the wrong side.

**Do**: verify focus order and keyboard navigation flow logically in RTL (ArrowRight
moves "back" in a mirrored tab strip).

**Do not**: leave keyboard handlers hardcoded to physical arrow directions for
directional navigation.

**Do**: when touching the odontogram or any canvas, define and document its
direction convention (tooth numbering is clinical convention, not locale) and keep
it constant across locales.

**Do not**: mirror clinical numbering by locale - FDI/Universal numbering does not
flip.

## Self-check

- [ ] `dir="rtl"` is the default and nothing overrides it per-component without a
      documented reason.
- [ ] No physical CSS properties outside documented exceptions.
- [ ] Directional icons mirrored; non-directional untouched; decisions recorded.
- [ ] Phones/codes/amounts/dates isolated (`<bdi>`/`unicode-bidi`) and render in
      correct order inside Arabic sentences.
- [ ] Arabic typography: no clipping at the set line-height, no letter-spacing, no
      uppercase, numerals per the rule.
- [ ] Keyboard/focus order verified in RTL.
- [ ] Print preview rendered and checked for Arabic shaping (screen + PDF).
- [ ] Screenshots attached to the PR: Arabic RTL, loaded and empty states.
- [ ] Senior behaviours (see `CLAUDE.md`): thought before coding (assumptions stated,
      questions asked); simplest solution that works, nothing speculative.
- [ ] Surgical diff: every changed line traces to the task; work done in small atomic
      steps.
- [ ] The test is the proof: ran the checks and read the output; self-reviewed the
      diff before reporting done.
- [ ] Skipped or unchecked items and known risks stated in the report; security scan
      of the diff done (no missing permission check, raw SQL, secret, or PII in logs).
