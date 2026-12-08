/** Mirrors apps/insurance/api (company_out, prices). Full fields need companies.read. */
export type CompanyKind = "percent" | "price_list";
/** PayerKind: who pays. An insurance company is not a corporate with a transfer letter. */
export type PayerKind = "insurance" | "corporate";

export interface Company {
  id: number;
  name: string;
  is_active: boolean;
  kind?: CompanyKind;
  payer_kind?: PayerKind;
  share_percent?: string | null;
  contract_start?: string | null;
  contract_end?: string | null;
  contact?: string;
}

export interface CompanyPriceRow {
  id: number;
  procedure: { id: number; name_ar: string };
  branch: { id: number; code: string };
  grade: string;
  amount: string;
  effective_from: string;
}

export interface CompanyBody {
  name?: string;
  is_active?: boolean;
  kind?: CompanyKind;
  /** Required on create: the server refuses a company that does not say who pays. */
  payer_kind?: PayerKind;
  share_percent?: string | null;
  contract_start?: string | null;
  contract_end?: string | null;
  contact?: string;
}

export interface CompanyPriceBody {
  procedure: number;
  branch: number;
  grade: string;
  amount: string;
  effective_from: string;
}

/** ApprovalStatus: spec 04's claim colours, blue waiting, yellow partial, green yes, red no. */
export type ApprovalStatus = "requested" | "approved" | "partial" | "rejected" | "canceled";

export interface ApprovalRow {
  id: number;
  entry: number;
  patient: number;
  patient_name: string;
  tooth: string;
  procedure: string;
  company: { id: number; name: string };
  /** The card's coverage, the number the reviewer is overruling; null for a cash patient. */
  coverage_percent: string | null;
  medical_card_number: string;
  status: ApprovalStatus;
  requested_amount: string;
  approved_percent: string | null;
  approved_amount: string | null;
  /**
   * What the company carries, the figure the bill and the claim read. `approved_amount` is null
   * when the reviewer answered with a percentage, so this is the one the row shows.
   */
  company_amount: string;
  /** The three figures the row shows (Youssef, 7 Dec): the total, the insurance share, the patient. */
  total_amount: string;
  /** The total is a one-off for this procedure, not the book price. */
  total_overridden: boolean;
  patient_amount: string;
  reason: string;
  sent_at: string;
  decided_at: string | null;
  decided_by: { id: number; full_name: string } | null;
  reask_reason: string;
  previous_rejection: { reason: string; decided_at: string | null } | null;
  /** The procedure was taken back after its line had already gone to the company. */
  reversed_after_sent?: boolean;
}

export interface ApprovalDecisionBody {
  /** The insurance share he types; the patient carries the rest of the total, floored at zero. */
  insurance_amount?: string | null;
  /** A one-off total for this procedure. It never changes the settings price. */
  total_amount?: string | null;
  /** The split is the answer: the company's share, and the patient carries the rest. */
  company_percent?: string | null;
  status?: "approved" | "partial" | "rejected";
  approved_percent?: string | null;
  reason?: string;
}

/** ClaimBatchStatus: the month's batch with a company (spec 04: مدفوعة، جزئية، أو متأخرة). */
export type ClaimBatchStatus = "open" | "submitted" | "paid" | "partial" | "late";

export interface ClaimBatchRow {
  id: number;
  company: { id: number; name: string };
  month: string;
  status: ClaimBatchStatus;
  claimed: string;
  paid: string;
  lines_count: number;
  submitted_at: string | null;
  settled_at: string | null;
  notes: string;
}

export interface ClaimLine {
  id: number;
  entry: number;
  patient: { id: number; full_name: string };
  tooth: string;
  procedure: string;
  /** What the company is asked for this procedure. */
  amount: string;
  claim_status: string | null;
  /** The company's answer on this line, and what it paid of it (Youssef, 7 Dec). */
  status: ClaimLineStatus;
  settled: string;
  reason: string;
}

export type ClaimLineStatus = "unsettled" | "paid" | "short" | "rejected";

export interface ClaimLineSettleBody {
  status: "paid" | "short" | "rejected";
  paid?: string;
  reason?: string;
}

export interface ClaimBatchDetail extends ClaimBatchRow {
  lines: ClaimLine[];
}

export interface ClaimBatchBody {
  company: number;
  month: string;
}

export interface ClaimSettleBody {
  paid: string;
  notes?: string;
}
