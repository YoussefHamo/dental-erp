/** Mirrors apps/reports/api/views.py::reports_out. Money arrives as EGP text ("850.00"), the
 *  same shape every other screen reads. */
export interface ReportMoneyRow {
  key: number;
  code: string;
  name: string;
  procedures: number;
  gross: string;
  discount: string;
  patient: string;
  company: string;
}

export interface ReportMoney {
  collected: string;
  cash: string;
  refunded: string;
  outstanding: string;
  invoices_issued: number;
}

export interface ReportCompanyRow {
  key: number;
  name: string;
  claimed: string;
  paid: string;
  due: string;
}

/** The line that walks a reader from the money card to the invoices it came from. */
export interface ReportBridge {
  invoices: number;
  invoiced: string;
  paid: string;
  advance: string;
  outstanding: string;
  /** Billed work a completed procedure stands behind. */
  backed: string;
  /** Billed work with no completed procedure behind it: consultations, services, unbilled work. */
  unbacked: string;
  completed_unbilled: string;
  completed_unbilled_count: number;
}

export interface ReportReceivables {
  claimed: string;
  paid: string;
  due: string;
  companies: ReportCompanyRow[];
}

export interface ReportAttendance {
  by_status: Record<string, number>;
  seen: number;
  missed: number;
  /** Basis points (12.5% = 1250). Null when the period had no visit to divide by. */
  no_show_bp: number | null;
}

export interface Report {
  start: string;
  end: string;
  scope: { all_branches: boolean; branches: { id: number; code: string; name_ar: string }[] };
  money: ReportMoney;
  bridge: ReportBridge;
  by_branch: ReportMoneyRow[];
  by_doctor: ReportMoneyRow[];
  by_procedure: ReportMoneyRow[];
  /** Null when the caller may not read claims: contracted money is the claims module's. */
  receivables: ReportReceivables | null;
  attendance: ReportAttendance;
}
