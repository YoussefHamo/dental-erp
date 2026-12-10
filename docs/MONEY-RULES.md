# Money rules (slice 3: invoicing, payments, shifts)

Binding for `apps/billing`. Each rule has a test. The test name starts with the rule number for
rules 1-26 and 37-39; rules 27-36 (the chart and the approvals) and rule 40 are tested under
descriptive names.
Where this file and `docs/spec/` differ, the spec wins. Built to the spec (04 "الفواتير والحسابات",
05, 06) and the approved prototype `invoice.html`.

## Numbers
1. Money is a whole number of piasters (`BigIntegerField`, suffix `_pt`). No float anywhere in
   `apps/billing` (a guard test greps for it). The API speaks EGP strings such as `"850.00"`: at most
   two decimals, never a JSON number, never negative.
2. The client never sends a total, paid or remaining amount. Unknown fields are a 400. The server
   computes everything.
3. `line_total = quantity x unit_price - line_discount`, with `0 <= line_discount <= quantity x unit_price`.
   `gross = sum(quantity x unit_price)`. `discount = sum(line_discount) + invoice_discount`, and the invoice
   discount is at most the sum of the line totals. `total = gross - discount >= 0`. `line_total` is
   the net the data carries; the paper prints the line's pre-discount price (`quantity x unit_price`)
   so the printed lines sum to `gross`, and a reversal prints its charge's price so the two cancel.

## Prices
4. The unit price is frozen on the line when it is added: the newest `effective_from <= invoice date`
   price for (procedure, branch, doctor grade). A price is never edited or deleted; a change is a new
   row with a new date, so old invoices do not move. No price for that day: 409 `no_price`.
   A price row with `branch` NULL is the center row, what a branch that has no row of its own
   charges: the read takes this branch's newest row first, and only then the center one. A branch
   row and a center row starting on the same day resolve to the branch row, and two rows sharing a
   date resolve to the newest row, so the answer never depends on row order. The unique-per-day
   constraint coalesces `branch` to 0 so two center rows for one day and grade cannot both exist
   (Postgres treats NULLs as distinct). A price may be dated in the past: it is safe because
   `InvoiceLine` carries its own `unit_price_pt` and never re-reads the price row.
5. Grades are rows (seeded: specialist, consultant; spec 04 line 32). A doctor with no grade cannot be invoiced.

## Discounts
6. A discount needs `invoices.discount` (owner, branch manager; not reception) and `money.edit`
   (rule 21): the money role, not the desk. Above the limit
   (setting, default 10% of gross) it needs `invoices.discount_unlimited` (owner only). A reason is
   required. Each discount change is audited with who, amount, reason, and the invoice before and after.
7. Discounts can only change while the invoice is a draft.

## Invoice life
8. `draft -> issued -> void`. A draft is editable; an issued invoice is never edited (lines, prices,
   discounts, patient, doctor). Paid / partly paid / unpaid is derived from payments, not stored.
   The invoice number is assigned at issue, never at draft: a draft has no number, and discarding
   a draft (delete, by `invoices.write`, soft-deleted with an audit row) leaves no gap in the series.
   A draft is deleted, never voided. Issued and void invoices keep their numbers.
9. Void needs `invoices.void` (owner, branch manager), a reason, zero net paid, and the invoice's shift
   still open. Rows are never deleted. A draft cannot be voided. After the shift closes, a correction is a refund (rule 14), never an edit.

## Payments
10. Methods: cash, card, Vodafone Cash, InstaPay, Orange Cash (spec; no installment company). Non-cash
    needs a reference. Amount is above zero. Only an issued invoice takes payments.
11. Net paid (payments minus refunds) never exceeds the total, whatever the interleaving: the invoice
    row is locked while checking. Excess is 409 `overpayment`. The one exception is an undo that
    drops the total below what was already received (rule 37): the difference is written as a
    patient credit in the same transaction, so nothing is ever overpaid and nothing is refunded
    behind the patient's back. A settled invoice takes no further payment - 409 `invoice_settled`,
    whose `details` carry `remaining_pt` 0 and the `credit_pt` - because paying it would mean nothing.
12. Every payment and refund is recorded in the collector's open shift. No open shift: 409 `no_open_shift`.
    Payment rows are immutable (a pre_save guard and a test).
13. Late collection: a payment for an invoice whose shift is already closed goes to the collector's
    current open shift, flagged `late_collection`, listed in that shift's close and on the receipt.
    It never goes into the closed shift. A bill's shift is the drawer where it was first collected,
    not a claim on it: a patient walks up to whichever desk is free, so any cashier with an open
    drawer takes the money, and it lands in their own shift. A refund of a closed-shift invoice
    carries the same flag and is listed as a late refund in the close of the shift that paid it out.
14. A refund is two people and two steps: the desk asks (`payments.refund_request`), مراجع
    الشركات approves (`payments.refund_approve`), the desk pays out (`payments.refund_execute`). No
    refund row exists without an approved request behind it - the direct path is closed, and the
    accountant has no part in it. The ask names one payment and an amount, needs a reason, and moves
    nothing: no shift, no cash, no row. A refund points at one payment and never at a refund, total
    refunds on a payment are at most its amount, and one open ask per payment is a database rule.
    The approval is bound to its figure: a different amount is a new ask. Nobody answers their own
    ask and nobody pays out their own approval, the owner included. The payout is a new row (kind
    refund) in the payer's open shift, uses the original payment's method, carries the approved
    amount and the ask's reason, and is audited with the request and the approver beside it.

## Installments
15. A part is a promise, not a payment. A plan's parts add up exactly to the balance when it was made,
    due dates rise strictly and are not in the past. Only recorded payments settle parts (in order,
    after the amount paid when the plan was made). Overdue: due date before today (Cairo) and not settled.
    The follow-up date is the earliest unsettled due date. A new plan replaces the old one (kept, inactive).
    Parts must always cover what is still owed. If a refund of money paid before the plan leaves the
    debt above the parts, the plan is flagged `needs_replan`, the uncovered amount is shown, and the
    follow-up date is today until a new plan is set. A void deactivates the plan. Setting a plan needs
    `installments.manage` (owner, manager, reception, accountant).

## Shifts
16. One open shift per user per branch. Opening float is zero or more.
    `expected_cash = float + cash payments - cash refunds + cash deposits taken in the shift`;
    `variance = counted - expected`. Totals per method are net of refunds, and the per-method table
    carries the deposits taken in that method. A deposit's cash belongs to the shift that took it
    and to no other: an invoice spending the deposit later moves no cash, so the shift where it is
    spent does not count it a second time. When a path to hand a deposit back in cash is built, that
    cash comes out of the drawer of the shift that hands it back.
17. Closing locks the shift row, writes the snapshot (expected, counted, variance, per method), and
    refuses any later payment, refund or invoice in it. A drawer closes when the money on its issued
    bills has been collected. If a bill on it still owes, the close is refused with 409
    `shift_unpaid_patients` and the refusal names the patients, their bills and what each still owes,
    so the desk can go and collect. Drafts do not count: an unissued draft holds no cash, so a
    doctor's completion can never stop a cashier closing a drawer they never touched. A drawer that
    still owes can only be closed by the owner or the branch manager, with a written reason
    (`override_reason`), and that reason is audited with the close. A cashier can walk out
    mid-shift, so the owner or the branch manager closes another cashier's drawer on a written
    reason whether or not it owes, and that close writes the same audit row as the owing case. One
    known case follows from rule 13: a bill belongs to the drawer that first collected it, so if a
    second drawer took part of it, the first drawer still shows the rest as owing and cannot close
    on its own word. The override is the way out, and it is the same reason box. A payment in flight and a close
    are serialised on the shift row: the payment is either in the close or refused with
    `no_open_shift`, never lost.
18. The branch manager reviews a closed shift (`shifts.review`); review does not change numbers.
## Everything else
19. Patient balance = what the chart says the patient still owes (rule 32): the patient share frozen
    on every completed procedure no issued invoice carries, plus the unpaid remainder of each issued
    invoice, minus unused deposits and minus the credit still held (an undo's credit is the clinic holding
    the patient's money, so a negative balance reads as "دائن للمريض"). Derived on read, never stored.
20. Every money mutation writes an audit row in the same transaction. Out of branch: 404.
21. Permissions: read invoices (owner, manager, reception, accountant); create, edit draft, issue
    (owner, manager, reception); discount (owner, manager); unlimited discount (owner); take payment
    (owner, manager, reception); refund (accountant, owner); void (owner, manager); open and close own
    shift (owner, manager, reception, accountant); review shifts (owner, manager, accountant); manage
    prices (owner). Doctors and warehouse see no revenue, collections or reports; list prices are
    not revenue, so doctors and reception hold `pricing.read` to quote a patient, and the accountant
    holds it to read the book. A branch manager holds `pricing.read` for their own branches only,
    never the consolidated book (spec 03). Writing prices stays `pricing.manage`, the owner alone,
    and a center row is owner-only whatever the branch grant.

    **Editing an existing amount is its own power** (Youssef, 6 Dec: "تعديل المبالغ" is not for
    everyone who can read money). `money.edit` is held by the owner (everything, by construction),
    the branch manager and the company reviewer; everyone else reads money amounts and never
    changes one. It covers the amount on a draft's lines, a line or invoice discount, a company
    price row, a company record's percent, the company and coverage percent on a patient (the
    insurance part of the money), and the percent a reviewer answers an approval with. It does not
    cover taking a payment, issuing, creating a draft from completed procedures, asking for a
    refund or setting an installment plan: those add money the server computed, and the desk keeps
    them. The check sits in the service that writes, not in the screen, so a grant in Settings for
    a neighbouring power never carries it; a refused write is 403 `money_edit_forbidden`. Recording
    a patient's company and card at registration is not an edit - changing them afterwards is.
22. Receipts print server numbers only, 80 mm, black and white, with a Code 128 barcode of the invoice number.

## Corporate patients (companies)
23. A contracted company (`insurance.Company`: name, active, optional contract dates, contact) has its
    own price list: `ProcedurePrice` rows with `company` set, per branch and doctor grade, effective-dated
    and never edited, exactly like the cash list (`company` NULL), and with the same center-row fallback
   when `branch` is NULL (rule 4). There is no second price table. Owner and
    branch manager add company prices (`companies.prices.manage`; Youssef, 4 Dec 2026: this overrides
    rule 21 for company lists only, the cash list stays owner-only). A manager adds prices only for their
    own branches (other branch: 404). Company records are created and edited by
    owner and branch manager (`companies.manage`), read in full by accountant and insurance auditor
    (`companies.read`); reception sees only id and name of active companies (`companies.pick`).
24. A patient is `cash` or `corporate`. Corporate needs a company and a medical card number
    (4 to 30 letters, digits or dashes, Latin only, upper-cased, unique per company among live
    patients); cash has neither. Spec 01 makes the payer category per visit; until visits exist the
    invoice is the visit: `create_draft` copies payer type, company and card number onto the invoice,
    and the invoice never reads them from the patient again. An issued invoice therefore does not move
    when the patient or the company list changes later. The receipt prints the company and card number.
25. A corporate invoice line is priced from that company's list only (rule 4 otherwise unchanged:
    frozen when the line is added). A procedure the company does not list is refused with 409
    `no_company_price`, naming the company and the procedure. It never falls back to the cash price.
    The invoice catalogue for a patient shows the company price, or none.
26. A draft for a corporate patient is refused (409) when the company is inactive
    (`company_inactive`) or has no contract in force today (`company_contract_ended`). A later change
    of a patient's payer type, company or card coverage needs a reason (400 `payer_reason_required`)
    and is audited with it; any payer, card or coverage change is refused while the patient has a
    draft invoice (409 `payer_change_with_draft`). Switching to cash clears company and card and puts
    the coverage back to 100%, so a card that covered part of the price never leaves a cash patient
    covered. An unchanged company is
    not re-checked, so editing an address never trips on an expired contract. Out of scope: company vs
    patient share, copay, claims, monthly company statements; a corporate invoice is collected in full
    like any invoice.

## Completed procedures (slice 4)

27. The chart is where money starts. A procedure type carries a link to a billing procedure; a
    type with no link cannot be marked Completed (400 `type_not_priced`) instead of completing at
    zero. Completing a procedure is the `chart.complete` permission, which the doctor role holds by
    default, the owner may grant to anyone, and the accountant holds outright (spec 03-roles;
    Youssef, 8 Dec). The grade the price is read at is the DOCTOR's grade, not the seat's: the
    completing person's own grade when that person is a billing doctor, otherwise the grade of the
    doctor already recorded on the entry, because the price is worked out on the doctor's grade and
    the profit lands with that doctor (Youssef, 07:53, 8 Dec). A row where neither side is a billing
    doctor is refused (409 `doctor_required`, "حدد الدكتور المعالج الأول") rather than priced at
    nothing, so an owner or a reviewer with no grade of his own completes a procedure the doctor
    recorded and prices it on that doctor's grade; that person is remembered on the entry
    (`completed_by`) and is the doctor an invoice line carries, even when someone else recorded the
    procedure; an entry completed before that column existed has no completer and falls back to the
    doctor recorded on it, and an invoice header names the completer of its first procedure (the
    lines carry the right doctor either way). The entry's own `doctor` is whoever recorded or
    completed it while holding a billing row, whatever their role name, so a granted manager set up
    as a billing doctor is attributed instead of the entry losing its doctor. Only Completed
    carries money: `completed_outside` is recorded with no price, is not billable and does not move
    the balance.
28. The price and the split are frozen on the entry at the moment it is Completed: `gross_pt`,
    `discount_pt`, `coverage_percent_bp`, `company_share_pt`, `patient_share_pt`, `price_source`
    (cash or company) and the `price` row that was read. Nothing recomputes them later, so a new
    price list never moves a completed procedure or an invoice made from it, and completing the
    same procedure again never re-prices it: the freeze happens only while the gross is empty.
29. A company is exactly one kind, chosen explicitly in settings and through the API (`kind` plus
    `share_percent`, spoken as a percent and stored in basis points). `price_list` companies have
    their own price rows and carry their coverage of them: the whole listed price unless the card
    covers less (rule 33), the patient paying the rest. `percent` companies have no price rows:
    the percent is taken from the CENTER price (3000 at 20% -> company 600, patient 2400), and the
    billing price list refuses to give a percent company a row (`percent_company_has_no_price_list`).
    A cash patient carries the whole price. The percent is stored in basis points, and the entry
    keeps it apart from the coverage used: `company_share_percent_bp` is a percent company's own
    percent, `coverage_percent_bp` is the share of the gross the company carried (rule 33).
30. Completing a procedure bills it. When the price is frozen (`_freeze_price`), the charge goes
    on the patient's open draft at their branch (`attach_completed_entry`), and the draft is opened
    if there is none - one draft per visit, every unbilled completed procedure of the patient inside
    it. A completion that finds no drawer open, no price, or nothing left for the patient still
    stands: the money stays in the patient's balance (rule 32) and the next completion sweeps it in.
    This is the SYSTEM's act, not a billing right: the draft belongs to the branch and to the open
    shift, its audit row is `invoice.draft_from_completion` naming the entry, and the doctor gains
    no issuing, editing or deleting power (rule 21). Issuing stays the cashier's act (rule 8).
    Three properties hold under concurrency, not only in sequence:
    - One draft per visit: the patient row is locked before the draft lookup, so simultaneous
      completions for one patient join one draft (reviewer, 5 Dec: six concurrent completions made
      six drafts).
    - The most recently opened open shift takes the draft, not the oldest: the oldest is often a
      stale morning drawer. Limitation, recorded: while two desks are open in one branch an auto
      draft belongs to whichever opened last, and issuing it books the money there.
    - Rule 26 applies to the system's draft too: an inactive company or a lapsed contract refuses
      the draft (`company_inactive`, `company_contract_ended`), the savepoint rolls back, and the
      completion stands with its money in the balance. The system never writes a silent draft for a
      company we are not billing. Changing a patient's payer while an auto draft is open is
      therefore refused too: finish or discard that draft first.
    The cashier's own path stays for work that is still unbilled (`create_draft_from_entries`), and
    it refuses an entry another draft already carries (`entry_already_invoiced`, 409). Each line
    carries that entry's `patient_share_pt` at the price row frozen on the entry, so the invoice adds
    up to what the patient owes and never re-prices. The line's doctor is the one who completed the
    entry (`completed_by`), not the one who recorded it, so the money follows the doctor whose grade
    priced it. An entry is billed at most once, only when Completed (`entry_not_completed`) and only
    when it has something left for the patient (`entry_nothing_to_pay`). The same tooth completed
    twice for the same procedure type ON THE SAME CAIRO DAY refuses the second charge
    (`entry_already_completed`, 409): a double submit is a second click, not a second filling, and
    a later day gets its own allowance (Youssef, 5 Dec). The day is the boundary, not the
    appointment, because the calendar path and the patient-file path are the same visit seen from
    two screens: one carries an appointment and the other carries none, and keyed on the
    appointment the two never saw each other and one tooth was completed and charged twice
    (reviewer, 5 Dec: tooth 31 gave 201 then 201, and four parallel mixed calls on tooth 33 made
    two). The day is still what keeps a filling three months ago from blocking a real one today,
    which is the allowance Youssef asked for. The day is the visit's own Cairo day when the
    completion came from the calendar and today in Cairo otherwise, and the check runs under the
    patient row lock, so two calls arriving together cannot both pass. Two partial unique indexes
    hold it at the database level as well (`one_live_completion_per_visit`,
    `one_live_completion_per_day`). Voiding or discarding the invoice
    releases its entries, and the corrected invoice bills them again.
    While an ISSUED invoice carries a procedure the chart cannot take it out of Completed (409
    `entry_invoiced`): the invoice is voided first, so the money and the chart never disagree. On a
    DRAFT that has taken no money, the doctor may take their own completion back - a wrong tooth in
    the chair is the doctor's to fix - and the line leaves, the draft is recounted, and a draft left
    with no lines is discarded (`invoice.line_released`). Once issued, the undo-request path of
    rule 37 stands.
31. A deposit (advance) is money the patient leaves before there is an invoice. It is not a payment:
    it has no invoice of its own, it follows the payment rules for method, reference and open shift,
    and it is audited. The first invoice issued after it takes it, oldest deposit first, up to what
    that invoice still needs; the rest stays on the patient. What is still owed after the deposits
    comes off the patient's credit (rule 37). Every invoice that takes part of a
    deposit writes an application row (`AdvanceUse`: deposit, invoice, amount), so a deposit can be
    split over invoices and what is left of it is always `amount - applications`. A voided invoice
    deletes only its own applications, so the rest of the deposit is not stranded. What an invoice
    has received is payments minus refunds plus the deposits it took. The cash of a deposit is
    money in the drawer of the shift that took it (rule 16), not of the shift where an invoice
    spends it.
32. The balance of a patient is the patient share frozen on every completed procedure that no ISSUED
    invoice carries - unbilled, or sitting on a draft that could still be discarded - plus the unpaid
    part of issued invoices, less what the patient has handed over (payments on issued invoices) and
    less the part of a deposit that no invoice has used. A draft therefore never hides a debt, and a
    voided invoice leaves its procedures owing and its deposit free again. Nothing is stored.
    The same rule governs the reports band's third line (`completed_unissued`): it counts completed
    work with no issued invoice behind it, whether that work sits in a draft or in no invoice at
    all, so discarding a draft moves the work from one to the other without ever clearing the figure.

## Card coverage (slice 5)

33. A corporate patient's card carries a coverage percent: `coverage_percent_bp` on the patient,
    10000 by default, which is the usual case - the company carries the whole listed price and the
    patient nothing (Youssef, voice 59382664). Reception records it from the physical card, speaks
    it as a percent (`coverage_percent`, 0 to 100) and the patient file shows it. A cash patient is
    never covered and keeps 100%. The freeze reads it: the company carries its coverage of the gross
    and the patient the rest, so a card covering 80% of a 2500.00 listed price leaves the patient
    500.00. Changing the coverage is a payer change (rule 26): it needs a reason, is audited with it,
    and is refused while a draft invoice is open. It never moves money already frozen on a completed
    procedure. A percent company's patient has no card coverage at all: the field is hidden, a
    value other than 100% is refused (`coverage_percent`), and the entry's coverage is the company's
    own percent of the center price. Per-service-group overrides for one patient are the extension
    after this, not part of it.

## Approvals (slice 5)

34. A company patient's procedure is approved before it is done. Reception starts the request at
    planning from the system (`POST /api/v1/chart/entries/<id>/approval/`), one open request per
    procedure (`approval_open`), and only for a procedure a company carries
    (`not_a_company_patient`). The request carries the company, the amount the company is expected
    to carry at the prices of the day (0 while no price applies yet) and when it was sent. The
    chart shows the colour next to the procedure: none for a cash patient, blue `requested`, yellow
    `partial`, green `approved`, red `rejected`.
35. The company reviewer answers (`approvals.decide`; reception cannot), and the split is the
    answer: the company's share of the gross, spoken as a percent from 0 to 100, recorded with who
    answered and when. The answer is read from that percent - 100 is a full approval, anything
    between is a partial, 0 is a rejection and still needs the reason the company gave - and a
    caller that sends both an outcome and a percent must agree with itself
    (`approval_status_contradicts_split`). The reviewer has the last word, so the typed percent IS
    the company's share when the procedure is completed: a rejected procedure is priced at the
    company's listed price and the patient carries the whole gross (coverage 0), a partial decision
    prices at the approved percent, and a full approval prices at 100% - the card's coverage is NOT
    applied on top of the answer (Youssef, 5 Dec: "يغطي زي ما المراجع بيقول، الكلمه الاخيره ترجع
    للمراجع"). At 100 on a 50% card the company carries the whole gross, and at 50 on an 80% card it
    carries half. The card is what applies when nobody answered, or when an answer predates this
    rule and carries no percent. The decision screen therefore starts the percent at the card's
    coverage and names the card beside it, so the reviewer sees the number he is overruling before
    he overrules it. The freeze is
    still the only place the amounts are written: an answer that arrives after the procedure was
    completed never edits the snapshot. It moves the difference in a row beside it
    (`EntryAdjustment`, reason from the answer), so the frozen gross and the split that was priced
    stay as they were and the patient's balance follows the answer. Two things stop a late answer:
    a claim for the month already sent to the company (`claim_batch_sent`), and a procedure whose
    frozen shares do not add up to its own price (`frozen_money_does_not_add_up`, 409), where no
    adjustment row can be honest and the owner repairs the row before the answer is recorded.
    Every approval endpoint is branch-scoped: asking, listing, answering and cancelling all read
    through the user's own branches, so another branch's procedure answers 404 - the insurance
    auditor included, which works only in the branches assigned to it. A request the company has
    not answered holds the procedure: completing it answers 409 `approval_pending`, and reception
    takes the request back (`POST /api/v1/approvals/<id>/cancel/`, audited) when the company never
    answers. After a rejection the clinic may ask again; the new request needs a reason and shows
    the rejection it answers. A second ask may be made on an already completed procedure, which is
    the only way a decision lands after the freeze: the money then moves in an adjustment row beside
    the frozen shares, never inside them, and the balance and the invoice read snapshot plus rows.
    A second decision is measured against what the entry carries now - the freeze plus the rows
    already beside it - so repeating a decision writes nothing, and a late approval after a late
    rejection restores the company's share. An invoiced procedure does take the late answer and the
    printed bill is never edited: an increase is a second charge beside the bill's line, a decrease
    comes off the balance, and anything already paid is settled through the refund path, with rule
    14 keeping the payout the owner's act.
36. The month's claim batch is the company's side of the money, and it is centre-wide: it is not
    branch-scoped. Only the owner, the accountant and the insurance auditor read claims
    (`claims.read`), and only the owner and the accountant build, send and settle them
    (`claims.manage`). Branch managers, reception and doctors have no claim access at all, in any
    branch. One batch per
    company per month carries the company share of every decided procedure completed in that month
    (`priced_at`); a rejected, undecided or cash procedure never enters. The batch stays open until
    it is sent, and a sent batch is never rebuilt or re-priced: a late decision after it answers 409
    `claim_batch_sent`, while a late decision on an open batch rewrites its line, or drops it on a
    rejection. `settle_batch` closes the month at the figure the company paid, never on a lump sum:
    every line carries its own figure first (`claim_batch_needs_line_figures` until it does), the
    total must equal the sum of those figures to the piaster (`claim_lines_do_not_add_up`
    otherwise), and the status is derived from that figure as `paid`, `partial` or `late`. Reception
    never types an amount: the company reviewer puts a figure on each procedure, and the accountant
    records what the company paid against those figures.

## Undoing a completion (slice 6)

37. A completion comes back by one of two doors, and whose money is on the procedure decides which.
    The undo request is the door for a procedure the company is part of: it reverses the bill, puts
    back what the bill took, and lets the month's claim follow the entry. The other door is the row
    itself - the status change from completed back to planned, and the soft delete beside it - and
    it answers to `chart.complete` or `chart.uncomplete`. On a row that is the patient's alone it
    is the bare status change: no reversal line, no `sync_line`, no shift, and no reason needed,
    though a reason given is kept on the audit row. On a row the company has money on - a company
    share, an adjustment row beside the freeze, or a live line on a month's claim - it is not a bare
    status change at all: it runs the undo in the same click, with the reason from the dialog, so
    the reversal line, the freeze moving onto it and `sync_line` all happen exactly as they do on
    the undo path. Only `chart.undo_direct` may take that click - the owner and the company
    reviewer - because a third party's money does not move on a branch manager's or an accountant's
    word: they are refused (409 `entry_company_share`) and told the undo request is the route.
    Youssef, 07:53, 8 Dec: if the owner is the one deleting, the undo is made at once with nobody's
    acceptance, because he is the highest role. A delete runs the reversal first and then takes the
    row off the chart, so a live claim line never outlives the entry it points at; a line on a month
    already with the company is marked at zero and kept, so the paper shows what was taken back; a
    revert leaves the row on the chart at planned with the reversal beside it. Each effect keeps its own audit row,
    and the delete's reason is on it. Until 8 Dec this rule read the other way, with the undo request
    as the only way out of completed; Youssef made the row a second way out (07:30, 8 Dec) so a
    procedure recorded on the wrong tooth is fixed from the chart without a request, a decision and
    a second person's time.
    Asking needs `chart.undo_request` (doctor, reception, branch manager, owner). A clinician's
    request is decided by `chart.undo_approve` (branch manager, owner); a reception request is
    confirmed by `chart.undo_confirm` - the completing doctor, any doctor of the branch when that
    doctor is gone, the owner always; and the owner may grant `chart.undo_direct` so one named
    doctor undoes at once from Settings. The requester never decides their own request, whatever
    they hold. A reason is required on every path and stays on the undo row and in the audit, and
    the owner gets an in-app alert on every applied undo, direct or approved (there is no admin
    role in this build, so the owner carries that alert)
    (spec 03). An undo moves money only when the bill it reverses has taken money - a payment or
    an applied deposit - and only then does it belong to a shift: the actor's own open shift when
    they have one, else the branch's currently open shift, most recently opened, and the reversal
    row names the shift that carried it; a branch with no open shift at all refuses (409
    `no_open_shift`, "مفيش شفت مفتوح في الفرع"), and a doctor is never told to open one. A bill
    that has taken nothing - an untouched issued bill, or an entry that was never invoiced -
    moves no money when it is reversed: no shift is needed and its reversal row names no drawer.
    That last sentence is a trade-off, not an oversight: `reversal_shift` is written and read by no
    service or selector, so a reversal with no shift cannot skew a drawer's totals. The drawer a
    money-moving undo demands is attribution, and refusing is safer than moving patient money with
    no shift on it. A
    procedure carrying a company share, an adjustment row or a claim line refuses
    (409 `entry_company_share`) and is handled from the companies screen instead: a doctor's undo
    never moves a third party's money. On the money side a reversal line of kind `reversal` is
    written on the same issued invoice at the charge's own frozen price - the charge and the
    frozen price are never touched - and the invoice's totals drop by exactly that amount in the
    same transaction. A closed shift's snapshot never moves; the reversal names the open shift
    that carried it. A charge that carried a line discount takes the discount with it when it is
    reversed: the invoice's gross, discount and total are recomputed from its live lines after
    every line write, so الخصم only ever counts discounts on charges that still stand and the
    printed lines always sum to الإجمالي (الإجمالي - الخصم = المطلوب). The printed line amount is
    the charged price before its line discount, and a reversal prints its charge's price, so the
    two cancel exactly; nothing is ever decremented in place. Each source of money goes back where it came from, in the same
    transaction: the deposits the bill took are released, so the advance's remainder goes back up
    and the next bill takes it again automatically (rule 31), while cash actually handed over
    becomes a patient credit row for what the bill no longer owes - a bill settled by a deposit
    returns to the deposit, a mixed bill splits into both, and the two always add up to what was
    paid. Rule 11 holds at every instant; the credit is not a refund (rule 14). The next invoice
    issued takes it, after the patient's deposits (rule 31), oldest credit first, up to what that
    invoice still needs, and writes an application row (`CreditUse`) that the invoice prints as its
    own line with the bill the credit came from; the rest stays on the patient and reduces the
    balance (rule 32). It can be asked back at any time through the ordinary refund ask on the
    payment it came from (rule 14: two people, the voucher), and cash a later invoice already took
    is not refundable twice (409 `refund_credit_spent`). A void or an undo of the invoice that took
    it gives it back. An entry that was never invoiced leaves no line and no credit, and one on a draft
    leaves the draft recomputed without it. An invoice-level discount the reversal would strand
    above the remaining gross refuses (409 `invoice_discount_blocks_undo`), because an issued
    invoice's discount is never recomputed. The entry returns to `planned`, its freeze moves
    column for column onto the undo row, and a later completion freezes anew at the price of that
    day. The decision and the application commit together: an approved request is always an
    applied one.

## Whose money a screen shows
38. A shift's money is the cashier's own. `money.own_shift` (reception holds it by default)
    narrows every money list to the shifts that person stood behind: the payments and deposits they
    took, the drawers they opened, and the invoices their shift can act on - an issued invoice that
    still owes something (an old debt is collectable at any desk, rule 19), an invoice of their own
    shift, and one they have taken money on, so the last payment does not make the row vanish under
    its receipt. Without it a list is the branch's, as before. The manager, the accountant and the
    auditor do not hold it, and the owner never does: the owner holds every permission by
    construction and spec 03 has them reading every branch, so the selector exempts them and
    `/auth/me/` answers `money_own_shift: false`. It narrows lists, never an act: one invoice of the
    branch still opens by id, so an old debt can be collected and a patient's receipt reprinted,
    and a payment lands in the drawer that took it (rule 16) whoever issued the invoice - which is
    the case the desk cares about, an invoice from an older shift paid today, whose cash is in
    today's expected cash and today's late collections. A patient's own file is whole - invoices,
    deposits and the balance (rule 32) - because a balance that counts only your own shift is a
    number nobody can use at the desk. Company money (approvals, claims) is branch money, not
    drawer money, and stays branch-scoped. A branch that wants its cashiers to see the branch's
    money takes the permission away in Settings; it ships held, so a fresh install never opens
    reception on the whole branch's takings.

## Refunds: the promise and the paper
39. An approved refund is a promise the clinic made, not money that moved: it writes no payment row
    and leaves the drawer alone until it is paid. It stays visible until it is paid or canceled - on
    the invoice (the request list and `pending_refund`) and on the patient's money list, which is
    where the file is opened - so a promise never becomes a number living in one screen. There is no
    expiry and no overdue flag: the refund is done at the desk with the patient standing there, so a
    stale approval is the rare case, and the valve is the branch manager canceling it with a reason,
    which the reviewer sees on his list. Paying it out prints the voucher the patient signs for
    receiving the money - patient, file number, invoice, amount, who approved it and when, the date
    and a signature line - and the print is recorded on the request, so a signed voucher in a drawer
    always has a row behind it. That row keeps the first print and the last print apart - who pulled
    the copy and when - and how many times, because a second copy of a signed paper is a thing
    someone asked for and the paper does not say who pulled it. The queue names the last printer on
    a reprint and the first on its own line: the original is the record, the reprint is the copy. One open ask per payment is a database
    constraint, so two desks asking at the same instant get the same answer as two asking one after
    the other - «already asked» - and never an error screen. The reviewer's screen is his own: one queue of asks carrying the
    patient, the invoice, the payment being reversed, the amount, who asked and why, with the
    company approval a click away, and two answers. A cashier's queue is the
    asks their own drawers answer for (rule 38); the manager's and the reviewer's are the branch's.

## Not built here (recorded)
Per-patient service-group overrides, a decision on an already completed procedure (the adjustment
row), the monthly claim batch and its payments, monthly company statements, ETA e-invoice, tax
numbers on the receipt, credit notes for invoices in a closed shift.

40. Every money record says who made it and when, and who touched it last and when (Youssef, 6 Dec).
    The rows carry it already (`created_by`, `created_at`, `updated_by`, `updated_at` on every
    billing model), and every money row the API returns carries the same four keys -
    `created_by {id, full_name}`, `created_at`, `updated_by`, `updated_at` - so no invoice, payment,
    deposit, refund request, credit or shift is anonymous on screen. The audit log stays the
    detailed record (rule 20); these four are the stamp on the row. Rows written before this
    release keep a null `updated_by` until their next write: the stamp is true of every write from
    here on, and it does not reach back over the book that already exists.
