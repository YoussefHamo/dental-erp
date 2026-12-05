import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import * as api from "./api";
/** Pages call the API through here so they stay behind the hooks boundary. */
export const billingApi = api;
import type { Shift } from "./types";

export const useCatalogue = (branch: number | undefined, doctor: number | undefined, patient?: number) =>
  useQuery({ queryKey: ["catalogue", branch, doctor, patient], queryFn: () => api.catalogue(branch as number, doctor as number, patient), enabled: !!branch && !!doctor });
export const useInvoice = (id: number | undefined) =>
  useQuery({ queryKey: ["invoice", id], queryFn: () => api.getInvoice(id as number), enabled: !!id });
export const useInvoices = (branch: number | undefined, shift?: number, status?: string) =>
  useQuery({
    queryKey: ["invoices", branch, shift, status],
    queryFn: () => api.listInvoices(branch as number, shift, status),
    enabled: !!branch,
  });
export const usePatientInvoices = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["invoices", "patient", patient], queryFn: () => api.listPatientInvoices(patient), enabled, retry: false });
export const useReceipt = (id: number | undefined, payment?: number) =>
  useQuery({ queryKey: ["receipt", id, payment], queryFn: () => api.getReceipt(id as number, payment), enabled: !!id });
export const useCurrentShift = (branch: number | undefined) =>
  useQuery({ queryKey: ["shift", "current", branch], queryFn: () => api.currentShift(branch as number), enabled: !!branch });

export const useShifts = (p: api.ShiftQuery) =>
  useQuery({ queryKey: ["shifts", p], queryFn: () => api.listShifts(p), enabled: !!p.branch });
export const useShift = (id: number | undefined) =>
  useQuery({ queryKey: ["shift", id], queryFn: () => api.getShift(id as number), enabled: !!id });
export function useReviewShift() {
  const qc = useQueryClient();
  return useMutation<Shift, ApiError, { id: number; note: string }>({
    mutationFn: ({ id, note }) => api.reviewShift(id, note),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["shifts"] });
      qc.invalidateQueries({ queryKey: ["shift"] });
    },
  });
}

export function useShiftActions(branch: number) {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["shift"] });
  const open = useMutation<Shift, ApiError, string>({ mutationFn: (opening_float) => api.openShift({ branch, opening_float }), onSettled: done });
  const close = useMutation<Shift, ApiError, { id: number; counted_cash: string; note: string }>({
    mutationFn: ({ id, ...b }) => api.closeShift(id, b), onSettled: done,
  });
  return { open, close };
}
export const useBillable = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["billable", patient], queryFn: () => api.billable(patient), enabled, retry: false });
export const useAdvances = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["advances", patient], queryFn: () => api.listAdvances(patient), enabled, retry: false });

/** Billing from the chart and deposits: both change what the patient owes. */
export function useMoneyActions(patient: number) {
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["billable", patient] });
    qc.invalidateQueries({ queryKey: ["advances", patient] });
    qc.invalidateQueries({ queryKey: ["balance", patient] });
    qc.invalidateQueries({ queryKey: ["invoices", "patient", patient] });
  };
  const fromChart = useMutation<import("./types").Invoice, ApiError, { entries: number[]; notes?: string }>({
    mutationFn: ({ entries, notes }) => api.invoiceFromCompleted(patient, entries, notes), onSettled: done,
  });
  const deposit = useMutation<import("./types").Advance, ApiError, { method: import("./types").Method; amount: string; reference?: string; note?: string }>({
    mutationFn: (b) => api.takeAdvance({ patient, ...b }), onSettled: done,
  });
  return { fromChart, deposit };
}
