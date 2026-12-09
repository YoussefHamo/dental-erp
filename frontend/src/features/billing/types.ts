export type Egp = string; // "850.00": the API never sends money as a number
export type Method = "cash" | "card" | "vodafone_cash" | "instapay" | "orange_cash";
export const METHODS: Method[] = ["cash", "card", "vodafone_cash", "instapay", "orange_cash"];

export interface Line {
  id: number; procedure: number; name_ar: string; tooth: string;
  doctor: { id: number; full_name: string }; quantity: number;
  unit_price: Egp; discount: Egp; discount_reason: string; total: Egp;
  /** `reversal` is an undo's negative line beside the charge, never an edit. */
  kind: "charge" | "reversal"; is_reversal: boolean;
}
export interface PaymentRow {
  id: number; kind: "payment" | "refund"; method: Method; amount: Egp; reference: string;
  payer_name: string; note: string; reason: string; refund_of: number | null;
  late_collection: boolean; received_at: string; shift: number;
  cashier: { id: number; full_name: string } | null;
}
export interface Part {
  position: number; due_date: string; amount: Egp; status: "paid" | "partial" | "due";
  overdue: boolean; outstanding: Egp;
}
export interface Plan { follow_up_date: string | null; overdue: boolean; overdue_amount: Egp; needs_replan: boolean; uncovered_amount: Egp; parts: Part[] }
export type InvoiceStatus = "draft" | "issued" | "void";
export type RefundStatus = "requested" | "approved" | "rejected" | "paid" | "canceled";
/** A refund ask, its answer, and the paper (MONEY-RULES 39). */
export interface RefundRequestRow {
  id: number; status: RefundStatus; amount: Egp; reason: string;
  branch: { id: number; code: string };
  invoice: { id: number; number: string | null };
  patient: { id: number; full_name: string; file_number: string };
  company: { id: number; name: string } | null;
  payment: { id: number; method: Method; amount: Egp; reference: string; received_at: string; late_collection: boolean };
  requested_by: { id: number; full_name: string }; requested_at: string;
  decided_by: { id: number; full_name: string } | null; decided_at: string | null; decision_note: string;
  paid_payment: number | null; paid_by: { id: number; full_name: string } | null; paid_at: string | null;
  voucher_print_count: number;
  /** The first print and the last print are kept apart: a reprint names who pulled that copy. */
  voucher_first_printed_at: string | null; voucher_first_printed_by: { id: number; full_name: string } | null;
  voucher_last_printed_at: string | null; voucher_last_printed_by: { id: number; full_name: string } | null;
  canceled_by: { id: number; full_name: string } | null; canceled_at: string | null; cancel_note: string;
  can_decide?: boolean; can_execute?: boolean; can_cancel?: boolean;
}
export interface InvoiceRow {
  id: number; number: string | null; status: InvoiceStatus; paid_state: "unpaid" | "partial" | "paid" | "void";
  invoice_date: string; branch: { id: number; code: string };
  patient: { id: number; full_name: string; file_number: string };
  doctor: { id: number; full_name: string }; total: Egp; paid: Egp; remaining: Egp;
  payer_type: "cash" | "corporate"; company: { id: number; name: string } | null;
  /** An approved refund nobody has paid yet: a promise the clinic made (rule 39). */
  pending_refund: { id: number; amount: Egp; approved_at: string | null } | null;
}
export interface Invoice extends InvoiceRow {
  appointment: number | null; shift: number; notes: string; discount_reason: string; void_reason: string;
  issued_at: string | null; lines: Line[]; gross: Egp; discount: Egp; invoice_discount: Egp;
  payments: PaymentRow[]; installments: Plan | null; patient_balance: Egp;
  refund_requests: RefundRequestRow[];
  /** What the clinic holds for the patient on this invoice after an undo (rule 37). */
  credit: Egp;
  /** The credit this bill took off the patient, and each application with the bill it came
   *  from, so the deduction is never a number nobody can place (rule 37). */
  credit_applied?: Egp;
  credit_uses?: { id: number; amount: Egp; used_at: string | null; from_invoice: { id: number; number: string | null } }[];
  medical_card_number: string;
}
/** A completed procedure the patient still owes for (billed from the chart). */
export interface BillableEntry {
  id: number; tooth: string; dentition: string; procedure_type: string; name_ar: string;
  completed_at: string; gross: Egp; company_share: Egp; patient_share: Egp;
}
/** Money the patient left before there was an invoice. */
export interface Advance {
  id: number; patient: number; patient_name: string; method: Method; amount: Egp;
  reference: string; note: string; received_at: string; invoice: number | null;
  applied: Egp; left: Egp;
}
export interface CatalogueItem { id: number; code: string; name_ar: string; category: string; unit_price: Egp | null }
export interface MethodTotals { payments: Egp; refunds: Egp; net: Egp; deposits: Egp }
/** A drawer in the branch, and who is sitting at it right now (Youssef, 6 Dec). */
export interface Counter {
  id: number;
  name: string;
  open_shift: { id: number; user: { id: number; full_name: string } } | null;
}

export interface Shift {
  id: number; branch: { id: number; code: string }; cashier: { id: number; full_name: string }; closed_by?: { id: number; full_name: string } | null;
  opened_at: string; closed_at: string | null; is_open: boolean; opening_float: Egp;
  /** The counter this person is sitting at for this shift, when the branch runs counters. */
  counter: { id: number; name: string } | null;
  /** Open with no counter in a branch that keeps counters: this drawer's bills answer nothing
   *  until it is closed and opened on one (MONEY-RULES 38, reviewer 6 Dec). */
  needs_counter: boolean;
  cash_collected: Egp; cash_refunded: Egp; cash_deposits: Egp; deposits: { count: number; total: Egp };
  expected_cash: Egp; counted_cash: Egp | null;
  variance: Egp | null; by_method: Record<Method, MethodTotals>;
  late_collections: { count: number; total: Egp }; late_refunds: { count: number; total: Egp }; invoices_issued: number; invoices_void: number;
  drafts: number; note: string; business_date: string;
  /** Whether this person may close a shift that still has unpaid patients, on the cashier's
   *  behalf and with a written reason. Read from the payload, never inferred from a role code. */
  can_override_close?: boolean;
  review_state: "open" | "pending" | "reviewed";
  reviewed_by: string | null; reviewed_at: string | null; review_note: string;
}
/** The review list: the shifts in scope plus how many of them still wait for a manager. */
export interface ShiftList { results: Shift[]; unreviewed: number; unreviewed_in_range: number }
export interface Receipt {
  clinic: { name_ar: string; name_en: string; branch_ar: string; branch_code: string };
  title: string; number: string; barcode: string; status: InvoiceStatus; printed_for: string;
  patient: { full_name: string; file_number: string };
  payer: null | { company: string; medical_card_number: string };
  lines: { name_ar: string; tooth: string; quantity: number; unit_price: Egp; discount: Egp; total: Egp; kind: "charge" | "reversal"; is_reversal: boolean }[];
  /** Every money figure is as of this payment: the bill as it stood when the money was taken, and
   *  what was left on it and on the patient right after. Nothing here moves later. */
  gross: Egp; discount: Egp; total: Egp;
  bill_remaining_after: Egp | null;
  remaining_after: Egp | null;
  drawer: Drawer | null;
  payment: null | {
    kind: "payment" | "refund"; method: Method; amount: Egp; reference: string;
    payer_name: string; late_collection: boolean; cashier: string;
    /** On a refund voucher: who approved it, when, and whether this is the voucher paper. */
    approved_by: string; approved_at: string | null; voucher: boolean;
  };
}
export interface LineDraft {
  key: number; procedure: number; name_ar: string; unit_price: Egp | null; quantity: number;
  tooth: string; discount: Egp; discount_reason: string; is_reversal?: boolean;
  /** The server's own line amounts on a saved invoice; a draft has none yet. */
  total?: Egp; net?: Egp;
}
export interface InvoiceBody {
  doctor: number; lines: { procedure: number; quantity: number; tooth: string; discount: Egp; discount_reason: string }[];
  invoice_discount: Egp; discount_reason: string; notes: string;
}

/** One line of a patient's statement: what happened, what it did to his money, and the balance
 *  after it. `counts` is false where a line names money already on the statement - a deposit
 *  paying a bill, or the credit an undo left with the clinic - so the balance never moves twice. */
export type StatementKind =
  | "charge"
  | "reversal"
  | "discount"
  | "adjustment"
  | "payment"
  | "refund"
  | "advance"
  | "advance_used"
  | "credit_used"
  | "credit";
/** The drawer a payment landed in: the shift, its cashier, and the counter when the branch runs
 *  counters. The shift is the drawer, so there is nothing else to look up. */
export interface Drawer {
  id: number;
  cashier: string;
  counter: string | null;
  opened_at: string;
  closed_at: string | null;
  is_open: boolean;
}
export interface StatementRow {
  date: string | null;
  kind: StatementKind;
  label: string;
  reference: string;
  amount: Egp;
  counts: boolean;
  balance: Egp;
  /** A payment and a refund name their own record, so the row can print that one payment's
   *  receipt, and the drawer the money landed in. */
  payment_id: number | null;
  invoice_id: number | null;
  shift: Drawer | null;
}
/** One bill's own paper, printed from the statement: the lines it was issued with, its discount and
 *  its total as they stood then, every payment taken against it, and what is left on it now. */
export interface BillPaperLine {
  name_ar: string;
  tooth: string | null;
  quantity: number;
  unit_price: Egp;
  discount: Egp;
  total: Egp;
  kind: string;
  is_reversal: boolean;
}
export interface BillPaperPayment {
  payment_id: number;
  date: string | null;
  kind: string;
  method: string;
  amount: Egp;
  shift: Drawer | null;
}
export interface BillPaper {
  invoice: { id: number; number: string; date: string; status: InvoiceStatus; doctor: string };
  clinic: { name_ar: string; name_en: string; branch_ar: string; branch_code: string };
  patient: { id: number; full_name: string; file_number: string };
  lines: BillPaperLine[];
  payments: BillPaperPayment[];
  gross: Egp;
  line_discount: Egp;
  invoice_discount: Egp;
  total: Egp;
  paid: Egp;
  /** The credit the clinic holds on this bill, when an undo left the patient owed money. */
  credit: Egp;
  /** What came off the bill after it was issued, in money: 0.00 unless a reversal landed later. */
  cancelled: Egp;
  remaining_now: Egp;
  /** True when the bill changed after it was issued: a reversal landed, or it was cancelled. */
  changed_after_issue: boolean;
  is_void: boolean;
}

/** The patient's own money, oldest first: what he was charged, what he paid, what is left. */
export interface PatientStatement {
  patient: number;
  patient_name: string;
  rows: StatementRow[];
  totals: { charged: Egp; paid: Egp; remaining: Egp };
}
