/** Mirrors apps/insurance/api (company_out, prices). Full fields need companies.read. */
export type CompanyKind = "percent" | "price_list";

export interface Company {
  id: number;
  name: string;
  is_active: boolean;
  kind?: CompanyKind;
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
  status: ApprovalStatus;
  requested_amount: string;
  approved_percent: string | null;
  approved_amount: string | null;
  reason: string;
  sent_at: string;
  decided_at: string | null;
  decided_by: { id: number; full_name: string } | null;
  reask_reason: string;
  previous_rejection: { reason: string; decided_at: string | null } | null;
}

export interface ApprovalDecisionBody {
  status: "approved" | "partial" | "rejected";
  approved_percent?: string | null;
  reason?: string;
}
