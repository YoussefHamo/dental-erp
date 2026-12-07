/** Mirrors apps/home/api/views.py::home_out. Money arrives as EGP text ("850.00") and times as
 *  ISO instants, exactly like every other screen reads them. */
import type { Status } from "../appointments/types";

export type HomeView = "team" | "own" | "basic";

export interface HomeAppointment {
  id: number;
  start: string;
  end: string;
  status: Status;
  reason: string;
  patient: { id: number; full_name: string; file_number: string };
  doctor: { id: number; full_name: string };
  branch: { id: number; code: string };
}

export interface HomeMoney {
  collected: string;
  cash: string;
  refunded: string;
  outstanding: string;
  invoices_issued: number;
}

export interface HomeBranchRow {
  id: number;
  code: string;
  name_ar: string;
  appointments: number;
  collected: string | null;
}

export interface HomeAppointments {
  total: number;
  by_status: Record<Status, number>;
  pending: number;
  /** Open visits still ahead of the clock. */
  upcoming: number;
  /** Booked or confirmed visits whose hour has passed without an arrival: late, not upcoming. */
  overdue: number;
  patients: { seen: number; new: number } | null;
  next: HomeAppointment[];
  /** The doctor's own column, in order. Empty for anyone drawing a branch-wide day. */
  rows: HomeAppointment[];
}

export interface HomeApprovalRow {
  id: number;
  patient_name: string;
  company: string;
  procedure: string;
  tooth: string;
  sent_at: string | null;
}

/** The reviewer's unanswered requests; null for anyone who cannot decide. */
export interface HomeApprovals {
  count: number;
  rows: HomeApprovalRow[];
}

export interface Home {
  date: string;
  today: string;
  view: HomeView;
  scope: { all_branches: boolean; branches: { id: number; code: string; name_ar: string }[] };
  appointments: HomeAppointments | null;
  money: HomeMoney | null;
  approvals_waiting: HomeApprovals | null;
  branches: HomeBranchRow[];
}
