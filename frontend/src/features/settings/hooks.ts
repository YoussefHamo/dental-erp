import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import {
  addDoctorException,
  addPrice,
  changeOwnPassword,
  createBranch,
  createStaff,
  fetchBranchDoctors,
  fetchBranchSchedule,
  fetchDoctorWeek,
  fetchGrades,
  fetchStatuses,
  removeDoctorException,
  resetStaffPassword,
  saveBranchHours,
  saveBranchSettings,
  saveDoctorWeek,
  createRole,
  deleteRole,
  fetchBranches,
  fetchCatalogue,
  fetchPriceBook,
  fetchProcedureTypes,
  fetchRoleOptions,
  fetchRoles,
  fetchStaff,
  saveOverrides,
  setProcedureTypeNote,
  settingsKeys,
  createClinic,
  renameClinic,
  deleteClinic,
  createCounter,
  renameCounter,
  deleteCounter,
  setCounterClinics,
  reorderCounters,
  updateBranch,
  updateRole,
  updateStaff,
} from "./api";
import type {
  ClinicRow,
  CounterRow,
  BranchSchedule,
  DoctorOption,
  CatalogueModule,
  DoctorDay,
  DoctorWeek,
  HoursBody,
  OverridesBody,
  PasswordBody,
  RoleBody,
  RoleOption,
  RoleRow,
  StaffBody,
  StaffCreateBody,
  StaffRow,
  StatusRow,
} from "./types";
import type {
  BranchBody,
  BranchCreateBody,
  BranchRow,
  PriceBody,
  PriceBook,
  PriceBookRow,
  ProcedureTypeRow,
} from "./types";

/** `enabled` keeps the screen from asking for data the person may not see yet. */
export const useRoles = (enabled = true) =>
  useQuery<RoleRow[], ApiError>({
    queryKey: settingsKeys.roles,
    queryFn: fetchRoles,
    retry: false,
    enabled,
  });

/** The role names a staff.manage person may pick from, when they cannot read /roles/. */
export const useRoleOptions = (enabled = true) =>
  useQuery<RoleOption[], ApiError>({
    queryKey: settingsKeys.roleOptions,
    queryFn: fetchRoleOptions,
    retry: false,
    enabled,
  });

export const useCatalogue = (enabled = true) =>
  useQuery<{ modules: CatalogueModule[] }, ApiError>({
    queryKey: settingsKeys.catalogue,
    queryFn: fetchCatalogue,
    retry: false,
    enabled,
  });

export const useStaff = (enabled = true) =>
  useQuery<StaffRow[], ApiError>({
    queryKey: settingsKeys.staff,
    queryFn: fetchStaff,
    retry: false,
    enabled,
  });

export const useBranches = (enabled = true) =>
  useQuery<BranchRow[], ApiError>({
    queryKey: settingsKeys.branches,
    queryFn: fetchBranches,
    retry: false,
    enabled,
  });

/** One branch's price book. The filter and the grade tab are part of the key, so a change to
 *  either refetches; the server answers with the source label beside every amount. */
export const usePriceBook = (branch: number | null, grade: string, q: string, enabled = true) =>
  useQuery<PriceBook, ApiError>({
    queryKey: [...settingsKeys.priceBook, branch, grade, q],
    queryFn: () => fetchPriceBook(branch as number, { grade, q }),
    retry: false,
    enabled: enabled && !!branch,
  });

/** The grade tabs, read separately from the rows: a filter or a failed row read never empties
 *  them. One request per branch, cached. */
export const useGradeList = (branch: number | null, enabled = true) =>
  useQuery<{ code: string; name_ar: string }[], ApiError>({
    queryKey: [...settingsKeys.priceBook, branch, "grades"],
    queryFn: () => fetchPriceBook(branch as number, {}).then((b) => b.grades),
    retry: false,
    enabled: enabled && !!branch,
  });

/** A price change is a new row dated from the chosen day (MONEY-RULES 1), so nothing is patched. */
export function useAddPrice() {
  const qc = useQueryClient();
  return useMutation<PriceBookRow, ApiError, PriceBody>({
    mutationFn: addPrice,
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.priceBook }),
  });
}

/** Create (no id) or edit one branch. Stopping a branch also clears the branch switcher. */
export function useSaveBranch(id?: number) {
  const qc = useQueryClient();
  return useMutation<BranchRow, ApiError, BranchBody | BranchCreateBody>({
    mutationFn: (body) =>
      id === undefined
        ? createBranch(body as BranchCreateBody)
        : updateBranch(id, body as BranchBody),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: settingsKeys.branches });
      void qc.invalidateQueries({ queryKey: ["auth"] });
    },
  });
}

export function useSaveRole(id?: number) {
  const qc = useQueryClient();
  return useMutation<RoleRow, ApiError, RoleBody>({
    mutationFn: (body) => (id === undefined ? createRole(body) : updateRole(id, body)),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: settingsKeys.roles });
      void qc.invalidateQueries({ queryKey: settingsKeys.staff });
    },
  });
}

export function useDeleteRole() {
  const qc = useQueryClient();
  return useMutation<void, ApiError, number>({
    mutationFn: deleteRole,
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.roles }),
  });
}

export function useSaveStaff(id: number) {
  const qc = useQueryClient();
  return useMutation<StaffRow, ApiError, StaffBody>({
    mutationFn: (body) => updateStaff(id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: settingsKeys.staff });
      void qc.invalidateQueries({ queryKey: settingsKeys.roles });
    },
  });
}

export function useSaveOverrides(id: number) {
  const qc = useQueryClient();
  return useMutation<StaffRow, ApiError, OverridesBody>({
    mutationFn: (body) => saveOverrides(id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.staff }),
  });
}

export function useCreateStaff() {
  const qc = useQueryClient();
  return useMutation<StaffRow, ApiError, StaffCreateBody>({
    mutationFn: createStaff,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: settingsKeys.staff });
      void qc.invalidateQueries({ queryKey: settingsKeys.roles });
    },
  });
}

export function useResetStaffPassword(id: number) {
  const qc = useQueryClient();
  return useMutation<StaffRow, ApiError, string>({
    mutationFn: (password) => resetStaffPassword(id, password),
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.staff }),
  });
}

export const useChangeOwnPassword = () =>
  useMutation<unknown, ApiError, PasswordBody>({ mutationFn: changeOwnPassword });

/** One branch's appointment settings: its week, its clinic count, its durations. */
export const useBranchSchedule = (branchId: number | null, enabled = true) =>
  useQuery<BranchSchedule, ApiError>({
    queryKey: [...settingsKeys.schedule, branchId],
    queryFn: () => fetchBranchSchedule(branchId as number),
    retry: false,
    enabled: enabled && !!branchId,
  });

export function useSaveBranchHours(branchId: number) {
  const qc = useQueryClient();
  return useMutation<BranchSchedule, ApiError, HoursBody[]>({
    mutationFn: (days) => saveBranchHours(branchId, days),
    onSuccess: (data) => {
      qc.setQueryData([...settingsKeys.schedule, branchId], data);
      void qc.invalidateQueries({ queryKey: settingsKeys.schedule });
      void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek });
    },
  });
}

export function useSaveBranchSettings(branchId: number) {
  const qc = useQueryClient();
  return useMutation<BranchSchedule, ApiError, { clinics_count: number; slot_durations: number[] }>({
    mutationFn: (body) => saveBranchSettings(branchId, body),
    onSuccess: (data) => {
      qc.setQueryData([...settingsKeys.schedule, branchId], data);
      void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek });
    },
  });
}

export const useDoctorWeek = (branchId: number | null, doctorId: number | null, enabled = true) =>
  useQuery<DoctorWeek, ApiError>({
    queryKey: [...settingsKeys.doctorWeek, branchId, doctorId],
    queryFn: () => fetchDoctorWeek(branchId as number, doctorId as number),
    retry: false,
    enabled: enabled && !!branchId && !!doctorId,
  });

export function useSaveDoctorWeek(branchId: number, doctorId: number) {
  const qc = useQueryClient();
  return useMutation<DoctorWeek, ApiError, DoctorDay[]>({
    mutationFn: (days) => saveDoctorWeek(branchId, doctorId, days),
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek }),
  });
}

export function useAddDoctorException(branchId: number, doctorId: number) {
  const qc = useQueryClient();
  return useMutation<
    unknown,
    ApiError,
    { date: string; day_off: boolean; start_time?: string | null; end_time?: string | null; note?: string; clinic?: number | null }
  >({
    mutationFn: (body) => addDoctorException(branchId, doctorId, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek }),
  });
}

export function useRemoveDoctorException() {
  const qc = useQueryClient();
  return useMutation<void, ApiError, number>({
    mutationFn: removeDoctorException,
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek }),
  });
}

export const useStatuses = (enabled = true) =>
  useQuery<StatusRow[], ApiError>({
    queryKey: settingsKeys.statuses,
    queryFn: fetchStatuses,
    retry: false,
    enabled,
  });

export const useGrades = (enabled = true) =>
  useQuery<{ code: string; name_ar: string }[], ApiError>({
    queryKey: ["settings", "grades"],
    queryFn: fetchGrades,
    retry: false,
    enabled,
  });

export const useBranchDoctors = (branchId: number | null, enabled = true) =>
  useQuery<DoctorOption[], ApiError>({
    queryKey: [...settingsKeys.schedule, branchId, "doctors"],
    queryFn: () => fetchBranchDoctors(branchId as number),
    retry: false,
    enabled: enabled && !!branchId,
  });


/** Clinics and counters: every write reloads the branch's settings panel. */
export function useCounterActions(branchId: number) {
  const qc = useQueryClient();
  const done = () => {
    void qc.invalidateQueries({ queryKey: [...settingsKeys.schedule, branchId] });
    void qc.invalidateQueries({ queryKey: settingsKeys.doctorWeek });
    void qc.invalidateQueries({ queryKey: ["schedule"] });
  };
  return {
    addClinic: useMutation<ClinicRow, ApiError, string>({
      mutationFn: (name) => createClinic(branchId, name), onSettled: done,
    }),
    renameClinic: useMutation<ClinicRow, ApiError, { id: number; name: string }>({
      mutationFn: ({ id, name }) => renameClinic(id, name), onSettled: done,
    }),
    removeClinic: useMutation<void, ApiError, number>({
      mutationFn: (id) => deleteClinic(id), onSettled: done,
    }),
    addCounter: useMutation<CounterRow, ApiError, { name: string; clinic_ids: number[] }>({
      mutationFn: ({ name, clinic_ids }) => createCounter(branchId, name, clinic_ids), onSettled: done,
    }),
    renameCounter: useMutation<CounterRow, ApiError, { id: number; name: string }>({
      mutationFn: ({ id, name }) => renameCounter(id, name), onSettled: done,
    }),
    removeCounter: useMutation<void, ApiError, number>({
      mutationFn: (id) => deleteCounter(id), onSettled: done,
    }),
    setClinics: useMutation<CounterRow, ApiError, { id: number; clinic_ids: number[] }>({
      mutationFn: ({ id, clinic_ids }) => setCounterClinics(id, clinic_ids), onSettled: done,
    }),
    reorder: useMutation<CounterRow[], ApiError, number[]>({
      mutationFn: (ids) => reorderCounters(branchId, ids), onSettled: done,
    }),
  };
}

/** The procedure-type list, cached under the price-book family: it is the same settings screen. */
export const useProcedureTypes = (enabled = true) =>
  useQuery<ProcedureTypeRow[], ApiError>({
    queryKey: settingsKeys.procedureTypes,
    queryFn: () => fetchProcedureTypes().then((r) => r.types),
    retry: false,
    enabled,
  });

/** Flipping the note is one PATCH; the list is refetched so a refused write shows as unchanged. */
export function useSetTypeNote() {
  const qc = useQueryClient();
  return useMutation<ProcedureTypeRow, ApiError, { id: number; xray_note: boolean }>({
    mutationFn: ({ id, xray_note }) => setProcedureTypeNote(id, xray_note),
    onSuccess: () => void qc.invalidateQueries({ queryKey: settingsKeys.procedureTypes }),
  });
}
