import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as api from "./api";
import type { Dentition } from "./types";

export const useChart = (patient: number, dentition: Dentition, enabled: boolean) =>
  useQuery({
    queryKey: api.chartKeys.one(patient, dentition),
    queryFn: () => api.fetchChart(patient, dentition),
    enabled,
    retry: false,
  });

function useInvalidate(patient: number) {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["chart", patient] });
}

export function useAddEntry(patient: number) {
  const invalidate = useInvalidate(patient);
  return useMutation({ mutationFn: (b: Parameters<typeof api.addEntry>[1]) => api.addEntry(patient, b), onSuccess: invalidate });
}

export function useSetEntryStatus(patient: number) {
  const invalidate = useInvalidate(patient);
  return useMutation({ mutationFn: (v: { entry: number; status: string }) => api.setEntryStatus(v.entry, v.status), onSuccess: invalidate });
}

export const usePlans = (patient: number, enabled: boolean) =>
  useQuery({
    queryKey: api.planKeys.list(patient),
    queryFn: () => api.fetchPlans(patient),
    enabled,
    retry: false,
  });

function usePlansInvalidate(patient: number) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: api.planKeys.list(patient) });
    void qc.invalidateQueries({ queryKey: ["chart", patient] });
  };
}

export function useCreatePlan(patient: number) {
  const invalidate = usePlansInvalidate(patient);
  return useMutation({ mutationFn: (b: { title: string; note?: string }) => api.createPlan(patient, b), onSuccess: invalidate });
}

export function useAcceptPlan(patient: number) {
  const invalidate = usePlansInvalidate(patient);
  return useMutation({ mutationFn: (plan: number) => api.acceptPlan(plan), onSuccess: invalidate });
}

export function useSetToothCondition(patient: number) {
  const invalidate = useInvalidate(patient);
  return useMutation({ mutationFn: (b: Parameters<typeof api.setToothCondition>[1]) => api.setToothCondition(patient, b), onSuccess: invalidate });
}
