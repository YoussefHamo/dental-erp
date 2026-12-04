/** Mirrors the Settings → Permissions endpoints (backend apps/core/api/role_views.py, staff_views.py). */

export interface RoleRow {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
  all_branches: boolean;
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
  is_active: boolean;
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
