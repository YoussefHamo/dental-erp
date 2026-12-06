/** Mirrors MeOutSerializer / BranchOutSerializer / RoleOutSerializer (backend apps/core/api/serializers.py). */
export interface Branch {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
  is_active: boolean;
}

export interface Role {
  code: string;
  name_ar: string;
  name_en: string;
  all_branches: boolean;
}

export interface Me {
  id: number;
  employee_id: string;
  full_name: string;
  email: string;
  role: Role;
  permissions: string[];
  branches: Branch[];
  /** The branch the day opens on when none is chosen: the last shift's branch (selectors.py). */
  default_branch_id?: number | null;
  /** True when the money screens answer for this person's own shifts only (MONEY-RULES 38). */
  money_own_shift: boolean;
  /** Whether this person may close a shift that still has unpaid patients, on the cashier's
   *  behalf and with a written reason. The screen reads this flag, never a role code. */
  can_override_close?: boolean;
  /** Set when the password was handed out by someone else and must be replaced first. */
  must_change_password?: boolean;
}
