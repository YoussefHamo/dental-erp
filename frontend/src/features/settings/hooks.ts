import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import {
  createRole,
  deleteRole,
  fetchBranches,
  fetchCatalogue,
  fetchRoles,
  fetchStaff,
  saveOverrides,
  settingsKeys,
  updateRole,
  updateStaff,
} from "./api";
import type { CatalogueModule, OverridesBody, RoleBody, RoleRow, StaffBody, StaffRow } from "./types";
import type { BranchRow } from "./types";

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
