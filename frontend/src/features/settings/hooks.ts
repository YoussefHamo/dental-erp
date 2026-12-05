import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import {
  addPrice,
  createBranch,
  createRole,
  deleteRole,
  fetchBranches,
  fetchCatalogue,
  fetchPriceBook,
  fetchRoles,
  fetchStaff,
  saveOverrides,
  settingsKeys,
  updateBranch,
  updateRole,
  updateStaff,
} from "./api";
import type { CatalogueModule, OverridesBody, RoleBody, RoleRow, StaffBody, StaffRow } from "./types";
import type {
  BranchBody,
  BranchCreateBody,
  BranchRow,
  PriceBody,
  PriceBook,
  PriceBookRow,
} from "./types";

/** `enabled` keeps the screen from asking for data the person may not see yet. */
export const useRoles = (enabled = true) =>
  useQuery<RoleRow[], ApiError>({
    queryKey: settingsKeys.roles,
    queryFn: fetchRoles,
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
