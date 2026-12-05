import { http } from "../../lib/http";
import type {
  BranchBody,
  BranchCreateBody,
  BranchRow,
  CatalogueModule,
  OverridesBody,
  PriceBody,
  PriceBook,
  PriceBookRow,
  RoleBody,
  RoleRow,
  StaffBody,
  StaffRow,
} from "./types";

export const settingsKeys = {
  roles: ["settings", "roles"] as const,
  catalogue: ["settings", "catalogue"] as const,
  staff: ["settings", "staff"] as const,
  branches: ["settings", "branches"] as const,
  priceBook: ["settings", "price-book"] as const,
};

interface Page<T> {
  results: T[];
  next: string | null;
}

export const fetchRoles = () => http.get<RoleRow[]>("/roles/");

export const createRole = (body: RoleBody) => http.post<RoleRow>("/roles/", body);

export const updateRole = (id: number, body: RoleBody) => http.patch<RoleRow>(`/roles/${id}/`, body);

export const deleteRole = (id: number) => http.delete<void>(`/roles/${id}/`);

export const fetchCatalogue = () => http.get<{ modules: CatalogueModule[] }>("/permissions/");

export const fetchStaff = () => http.get<StaffRow[]>("/staff/");

export const updateStaff = (id: number, body: StaffBody) =>
  http.patch<StaffRow>(`/staff/${id}/`, body);

export const saveOverrides = (id: number, body: OverridesBody) =>
  http.patch<StaffRow>(`/staff/${id}/permissions/`, body);

export const fetchBranches = async (): Promise<BranchRow[]> => {
  const page = await http.get<Page<BranchRow>>("/branches/?page_size=200");
  return page.results;
};

export const createBranch = (body: BranchCreateBody) => http.post<BranchRow>("/branches/", body);

export const updateBranch = (id: number, body: BranchBody) =>
  http.patch<BranchRow>(`/branches/${id}/`, body);

/** The price book for one branch: every service and grade, today's price and its source. */
export const fetchPriceBook = (branch: number, q: { grade?: string; q?: string } = {}) => {
  const params = new URLSearchParams({ branch: String(branch) });
  if (q.grade) params.set("grade", q.grade);
  if (q.q) params.set("q", q.q);
  return http.get<PriceBook>(`/billing/prices/?${params.toString()}`);
};

export const addPrice = (body: PriceBody) => http.post<PriceBookRow>("/billing/prices/", body);
