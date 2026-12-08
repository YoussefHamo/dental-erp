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
  return useMutation({ mutationFn: (v: { entry: number; status: string; reason?: string }) =>
      api.setEntryStatus(v.entry, v.status, v.reason), onSuccess: invalidate });
}

/** Take a procedure off the chart. The chart refetches; the statement drops it on its own side. */
export function useDeleteEntry(patient: number) {
  const invalidate = useInvalidate(patient);
  return useMutation({
    mutationFn: (v: { entry: number; reason: string }) => api.deleteEntry(v.entry, v.reason),
    onSuccess: invalidate,
  });
}

/** Was this procedure approved on this tooth before? Asked at the moment a tooth is charted, so it
 *  is a call the click makes, not a query a render runs. */
export function usePriorApproval(patient: number) {
  return useMutation({
    mutationFn: (v: { tooth: string; procedureType: number }) =>
      api.fetchPriorApproval(patient, v.tooth, v.procedureType),
  });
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

export function useRequestUndo(patient: number) {
  const invalidate = useInvalidate(patient);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { entry: number; reason: string }) => api.requestUndo(v.entry, v.reason),
    onSuccess: () => {
      invalidate();
      void qc.invalidateQueries({ queryKey: api.undoKeys.queue });
    },
  });
}

export const useUndoQueue = (enabled: boolean) =>
  useQuery({
    queryKey: api.undoKeys.queue,
    queryFn: () => api.fetchUndoRequests(),
    enabled,
    retry: false,
    refetchInterval: 60_000,
  });

export function useUndoQueueActions() {
  const qc = useQueryClient();
  const done = () => {
    void qc.invalidateQueries({ queryKey: api.undoKeys.queue });
    void qc.invalidateQueries({ queryKey: ["chart"] });
  };
  const decide = useMutation({
    mutationFn: (v: { undo: number; decision: "approve" | "refuse"; note?: string }) =>
      api.decideUndo(v.undo, { decision: v.decision, note: v.note }),
    onSuccess: done,
  });
  const cancel = useMutation({ mutationFn: (undo: number) => api.cancelUndo(undo), onSuccess: done });
  return { decide, cancel };
}
