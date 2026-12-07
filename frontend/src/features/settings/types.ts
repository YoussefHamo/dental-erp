/** Mirrors the Settings → Permissions endpoints (backend apps/core/api/role_views.py, staff_views.py). */

/** A role as a picker needs it: a name and whether it sees every branch. staff.manage gets these
 *  from /staff/role-options/; the permission sets behind them stay with roles.manage. */
export interface RoleOption {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
  all_branches: boolean;
}

export interface RoleRow extends RoleOption {
  is_system: boolean;
  permissions: string[];
  users_count: number;
}

export interface RoleBody {
  code?: string;
  name_ar: string;
  name_en: string;
  permissions?: string[];
  all_branches?: boolean;
}

export interface CataloguePermission {
  codename: string;
  name_ar: string;
  name_en: string;
}

export interface CatalogueModule {
  module_ar: string;
  module_en: string;
  permissions: CataloguePermission[];
}

export interface StaffRole {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
}

export interface StaffBranch {
  id: number;
  code: string;
  name_ar: string;
}

export type OverrideEffect = "grant" | "deny";

export interface Override {
  codename: string;
  effect: OverrideEffect;
}

export interface StaffRow {
  id: number;
  employee_id: string;
  full_name: string;
  role: StaffRole;
  branches: StaffBranch[];
  overrides: Override[];
  permissions: string[];
  must_change_password?: boolean;
  grade?: string;
  grade_name?: string;
}

/** A new person. The password is temporary: they must replace it at the first sign-in. */
export interface StaffCreateBody {
  employee_id: string;
  full_name: string;
  email?: string;
  role_id: number;
  branch_ids: number[];
  grade?: string;
  password: string;
}

export interface StaffBody {
  role?: number;
  branches?: number[];
  reason?: string;
}

export interface OverridesBody {
  overrides: Override[];
}

export interface BranchRow {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
  address: string;
  phone: string;
  is_active: boolean;
}

/** A branch can be renamed and reached; its code is the one thing that never changes. */
export interface BranchBody {
  name_ar?: string;
  name_en?: string;
  address?: string;
  phone?: string;
  is_active?: boolean;
  /** Recorded with the audit row. Required by the screen when a branch is stopped. */
  reason?: string;
}

export interface BranchCreateBody {
  code: string;
  name_ar: string;
  name_en?: string;
  address?: string;
  phone?: string;
}

/** Where a price row came from: this branch's own row, or the center row it inherits. */
export type PriceSource = "branch" | "center";

export interface PendingPrice {
  amount: string;
  effective_from: string;
  source: PriceSource;
}

/** One cell of the price book: a service and a doctor grade, for one branch. */
export interface PriceBookRow {
  procedure: number;
  code: string;
  name_ar: string;
  category: string;
  is_active: boolean;
  grade: string;
  amount: string | null;
  effective_from: string | null;
  source: PriceSource | null;
  /** A change dated after today, so a queued price is never invisible. */
  pending: PendingPrice | null;
}

export interface PriceBook {
  branch: { id: number; code: string; name_ar: string };
  grades: { code: string; name_ar: string }[];
  rows: PriceBookRow[];
}

export interface PriceBody {
  procedure: number;
  /** null writes the center row; the screen writes the branch it is showing. */
  branch: number | null;
  grade: string;
  amount: string;
  effective_from: string;
}

/** Money permissions: granting one moves money, so the screen says so before it is saved. */
export const MONEY_PERMISSIONS = new Set([
  "invoices.write",
  "invoices.discount",
  "invoices.discount_unlimited",
  "invoices.void",
  "payments.take",
  "payments.refund",
  "installments.manage",
  "shifts.manage",
  "shifts.review",
  "pricing.manage",
  "companies.prices.manage",
  "claims.manage",
  // Completing a procedure is where the money is priced and frozen, so it moves money too.
  "chart.complete",
]);

/** Settings → المواعيد. One branch's week, its clinics and the durations it books. */
export interface ScheduleDay {
  weekday: number;
  open_time: string | null;
  close_time: string | null;
  is_default: boolean;
}

/** A clinic as a row: the name is its identity, never the number (Youssef, 6 Dec). */
export interface ClinicRow {
  id: number;
  name: string;
  sort_order: number;
}

/** A counter: a named group of clinics in one branch, in the order it lists them. */
export interface CounterRow {
  id: number;
  name: string;
  sort_order: number;
  clinic_ids: number[];
}

export interface BranchSchedule {
  branch_id: number;
  hours: ScheduleDay[];
  clinics_count: number;
  slot_durations: number[];
  allowed_durations: number[];
  /** The branch's clinics as rows, and the counters grouping them. Both empty until someone makes them. */
  clinics: ClinicRow[];
  counters: CounterRow[];
}

export interface HoursBody {
  weekday: number;
  open_time: string;
  close_time: string;
}

export interface DoctorDay {
  weekday: number;
  start_time: string;
  end_time: string;
  break_start: string | null;
  break_end: string | null;
  /** The old number label, kept for a week saved before clinics were rows. The editor never sends
   *  it: a day is saved with the clinic the person picked by name. */
  clinic_number?: number | null;
  /** The clinic row the day sits in, by id, and its name. The name is what every screen shows. */
  clinic?: number | null;
  clinic_name?: string | null;
}

export interface DoctorExceptionRow {
  id: number;
  date: string;
  day_off: boolean;
  start_time: string | null;
  end_time: string | null;
  note: string;
  /** The clinic the doctor sits in that date, by id and name. Null on a day off. */
  clinic: number | null;
  clinic_name: string | null;
}

export interface DoctorWeek {
  doctor_id: number;
  branch_id: number;
  days: DoctorDay[];
  exceptions: DoctorExceptionRow[];
  branch?: BranchSchedule;
}

export interface StatusRow {
  code: string;
  name_ar: string;
  holds_slot: boolean;
  releases_slot: boolean;
  next: string[];
}

export interface PasswordBody {
  current_password: string;
  new_password: string;
}

export interface DoctorOption {
  id: number;
  employee_id: string;
  full_name: string;
  days: number;
}

/** One row of the procedure-type list the chart draws from. `xray_note` is the setting the
 *  prices screen edits: the chart shows "بحاجة لأشعة" on that type's rows, and never blocks. */
export interface ProcedureTypeRow {
  id: number;
  code: string;
  name_ar: string;
  color: string;
  sort: number;
  xray_note: boolean;
}
