/** Mirrors apps/chart/api/serializers.py. */
export type Dentition = "permanent" | "primary";
export type ChartView = "side" | "top";

export interface ProcedureType {
  id: number;
  code: string;
  name_ar: string;
  color: string;
  sort: number;
  /** This procedure needs an X-ray first: the row carries "بحاجة لأشعة". A warning, never a gate. */
  xray_note: boolean;
}

export type UndoStatus = "requested" | "approved" | "refused" | "cancelled";

/** The undo, right on the entry (MONEY-RULES 37): reason, who asked, who decided, when. */
export interface UndoRow {
  id: number;
  entry: number;
  status: UndoStatus;
  reason: string;
  requested_by: { id: number; name: string };
  requested_at: string;
  decided_by: { id: number; name: string } | null;
  decided_at: string | null;
  decision_note: string;
  direct: boolean;
  applied_at: string | null;
  patient: number;
  patient_name: string;
  branch: number;
  branch_name: string;
  tooth: string;
  procedure: string;
  /** Present while the request waits: who it waits on, null when any branch doctor can answer. */
  waiting_on?: { id: number; name: string } | null;
  /** Present on chart-entry payloads while the request waits: may this viewer answer it. */
  can_decide?: boolean;
}

/** A row of the queue: an UndoRow plus whether this caller may answer it. */
export interface UndoQueueRow extends UndoRow {
  can_decide: boolean;
}

export interface ToothEntry {
  id: number;
  dentition: Dentition;
  tooth: string;
  procedure_type: ProcedureType;
  surface: string;
  status: string;
  doctor: { id: number; name: string } | null;
  note: string;
  /** Spec 04's claim colour: null for a cash patient, else the last answer's status. */
  claim_status: ClaimStatus | null;
  /**
   * The colour the chart paints, read off the money (Youssef, 7 Dec): green only when the company
   * covers the whole price, yellow when the patient carries a share, blue while the request is out,
   * red on a rejection, the muted dash when nobody asked.
   */
  claim_band: ClaimBand | null;
  /** The row's money from the server, the same tuple the band is read off. Null when unpriced. */
  money: { total: string; company: string | null; patient: string } | null;
  /** Does the company carry a share of this row? Its two exits then run the undo path, which will
   *  not move a third party's money without a reason (Youssef, 07:53, 8 Dec). */
  company_money?: boolean;
  /** The latest undo that was not taken back; null when none was ever asked. */
  undo: UndoRow | null;
  created_at: string;
}

export type ClaimStatus = "none" | "requested" | "partial" | "approved" | "rejected";

export type ClaimBand = "none" | "waiting" | "full" | "share" | "rejected";

export interface ToothCondition {
  id: number;
  dentition: Dentition;
  tooth: string;
  condition: string;
}

export interface ChartData {
  patient: number;
  dentition: Dentition | null;
  entries: ToothEntry[];
  tooth_conditions: ToothCondition[];
  procedure_types: ProcedureType[];
}

export type PlanStatus = "proposed" | "accepted" | "superseded";

export interface TreatmentPlan {
  id: number;
  title: string;
  status: PlanStatus;
  note: string;
  doctor: { id: number; name: string } | null;
  accepted_at: string | null;
  accepted_by: { id: number; name: string } | null;
  created_at: string;
  entries: ToothEntry[];
  summary: { count: number; teeth: string[]; types: string[] };
}

/** Was there an approval for this procedure on this tooth before? (Youssef, 5 Dec) */
export type PriorApproval = {
  found: boolean;
  status?: string;
  decided_on?: string | null;
  entry?: number;
  approved_percent_bp?: number | null;
  company?: string;
};
