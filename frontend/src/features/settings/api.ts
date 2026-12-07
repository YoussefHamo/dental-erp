import { http } from "../../lib/http";
import type {
  BranchBody,
  BranchSchedule,
  DoctorDay,
  DoctorExceptionRow,
  DoctorOption,
  DoctorWeek,
  HoursBody,
  PasswordBody,
  BranchCreateBody,
  BranchRow,
  CatalogueModule,
  OverridesBody,
  PriceBody,
  PriceBook,
  PriceBookRow,
  ProcedureTypeRow,
  RoleBody,
  RoleOption,
  RoleRow,
  StaffBody,
  StaffCreateBody,
  StaffRow,
  StatusRow,
  ClinicRow,
  CounterRow,
} from "./types";

export const settingsKeys = {
  roles: ["settings", "roles"] as const,
  roleOptions: ["settings", "role-options"] as const,
  catalogue: ["settings", "catalogue"] as const,
  staff: ["settings", "staff"] as const,
  branches: ["settings", "branches"] as const,
  priceBook: ["settings", "price-book"] as const,
  schedule: ["settings", "schedule"] as const,
  doctorWeek: ["settings", "doctor-week"] as const,
  statuses: ["settings", "statuses"] as const,
  procedureTypes: ["settings", "procedure-types"] as const,
};

interface Page<T> {
  results: T[];
  next: string | null;
}

export const fetchRoles = () => http.get<RoleRow[]>("/roles/");

/** The roles a staff.manage person may hand out (names only: the permission sets are the owner's). */
export const fetchRoleOptions = () => http.get<RoleOption[]>("/staff/role-options/");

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

/** Add a person. The server sets must_change_password, so their first sign-in must replace it. */
export const createStaff = (body: StaffCreateBody) => http.post<StaffRow>("/staff/", body);

/** Hand someone a temporary password (staff.manage: owner, branch manager, HR). */
export const resetStaffPassword = (id: number, password: string) =>
  http.post<StaffRow>(`/staff/${id}/password/`, { password });

/** The person changes their own password. */
export const changeOwnPassword = (body: PasswordBody) => http.post<unknown>("/auth/password/", body);

export const fetchBranchSchedule = (branchId: number) =>
  http.get<BranchSchedule>(`/settings/branches/${branchId}/`);

export const saveBranchHours = (branchId: number, days: HoursBody[]) =>
  http.put<BranchSchedule>(`/settings/branches/${branchId}/hours/`, { days });

export const saveBranchSettings = (
  branchId: number,
  body: { clinics_count: number; slot_durations: number[] },
) => http.put<BranchSchedule>(`/settings/branches/${branchId}/appointments/`, body);

export const createClinic = (branchId: number, name: string) =>
  http.post<ClinicRow>(`/settings/branches/${branchId}/clinics/`, { name });

export const renameClinic = (id: number, name: string) =>
  http.patch<ClinicRow>(`/settings/clinics/${id}/`, { name });

export const deleteClinic = (id: number) => http.delete<void>(`/settings/clinics/${id}/`);

export const createCounter = (branchId: number, name: string, clinic_ids: number[]) =>
  http.post<CounterRow>(`/settings/branches/${branchId}/counters/`, { name, clinic_ids });

export const renameCounter = (id: number, name: string) =>
  http.patch<CounterRow>(`/settings/counters/${id}/`, { name });

export const deleteCounter = (id: number) => http.delete<void>(`/settings/counters/${id}/`);

export const setCounterClinics = (id: number, clinic_ids: number[]) =>
  http.put<CounterRow>(`/settings/counters/${id}/clinics/`, { clinic_ids });

export const reorderCounters = (branchId: number, counter_ids: number[]) =>
  http.put<CounterRow[]>(`/settings/branches/${branchId}/counters/`, { counter_ids });

export const fetchDoctorWeek = (branchId: number, doctorId: number) =>
  http.get<DoctorWeek>(`/settings/branches/${branchId}/doctors/${doctorId}/`);

export const saveDoctorWeek = (branchId: number, doctorId: number, days: DoctorDay[]) =>
  http.put<DoctorWeek>(`/settings/branches/${branchId}/doctors/${doctorId}/`, { days });

export const addDoctorException = (
  branchId: number,
  doctorId: number,
  body: { date: string; day_off: boolean; start_time?: string | null; end_time?: string | null; note?: string; clinic?: number | null },
) => http.post<DoctorExceptionRow>(`/settings/branches/${branchId}/doctors/${doctorId}/exceptions/`, body);

export const removeDoctorException = (id: number) =>
  http.delete<void>(`/settings/exceptions/${id}/`);

export const fetchStatuses = () => http.get<StatusRow[]>("/statuses/");

export const fetchBranchDoctors = (branchId: number) =>
  http.get<DoctorOption[]>(`/settings/branches/${branchId}/doctors/`);

export const fetchGrades = () =>
  http.get<{ code: string; name_ar: string }[]>("/billing/grades/");

/** The procedure types as the chart knows them, for the X-ray note setting. */
export const fetchProcedureTypes = () =>
  http.get<{ types: ProcedureTypeRow[] }>("/chart/procedure-types/");

/** One flag, one write: the type keeps its name, colour and price. */
export const setProcedureTypeNote = (id: number, xrayNote: boolean) =>
  http.patch<ProcedureTypeRow>(`/chart/procedure-types/${id}/`, { xray_note: xrayNote });
