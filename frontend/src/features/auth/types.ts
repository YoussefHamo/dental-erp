export interface BranchInfo {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
}

export interface UserInfo {
  id: number;
  employee_id: string;
  username: string;
  full_name: string;
  role: "owner" | "branch_manager" | "doctor" | "reception";
  permissions: string[];
  branches: BranchInfo[];
}

export function hasPerm(user: UserInfo | null | undefined, perm: string): boolean {
  return Boolean(user && user.permissions.includes(perm));
}
