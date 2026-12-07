import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import * as api from "./api";
/** Pages call the API through here so they stay behind the hooks boundary. */
export const billingApi = api;
import type { RefundRequestRow, Shift } from "./types";

export const useCatalogue = (branch: number | undefined, doctor: number | undefined, patient?: number) =>
  useQuery({ queryKey: ["catalogue", branch, doctor, patient], queryFn: () => api.catalogue(branch as number, doctor as number, patient), enabled: !!branch && !!doctor });
export const useInvoice = (id: number | undefined) =>
  useQuery({ queryKey: ["invoice", id], queryFn: () => api.getInvoice(id as number), enabled: !!id });
export const useInvoices = (branch: number | undefined, q: api.InvoiceListQuery = {}) =>
  useQuery({
    queryKey: ["invoices", branch, q.shift ?? 0, q.status ?? "", q.unpaid ? 1 : 0, q.counter ?? 0, q.limit ?? 50],
    queryFn: () => api.listInvoices(branch as number, q),
    enabled: !!branch,
  });
export const usePatientInvoices = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["invoices", "patient", patient], queryFn: () => api.listPatientInvoices(patient), enabled, retry: false });
export const useReceipt = (id: number | undefined, payment?: number) =>
  useQuery({ queryKey: ["receipt", id, payment], queryFn: () => api.getReceipt(id as number, payment), enabled: !!id });
/** One bill's own paper. Fetched when a bill is asked for, because it is printed, not browsed. */
export const useBill = (id: number | null) =>
  useQuery({ queryKey: ["bill", id], queryFn: () => api.getBill(id as number), enabled: !!id });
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
  const done = () => {
    qc.invalidateQueries({ queryKey: ["shift"] });
    // The review list shows the same drawers, so a close has to reach it too.
    qc.invalidateQueries({ queryKey: ["shifts"] });
  };
  const open = useMutation<Shift, ApiError, { opening_float: string; counter?: number | null }>({
    mutationFn: (b) => api.openShift({ branch, ...b }), onSettled: done,
  });
  const close = useMutation<Shift, ApiError, { id: number; counted_cash: string; note: string; override_reason?: string }>({
    mutationFn: ({ id, ...b }) => api.closeShift(id, b), onSettled: done,
  });
  return { open, close };
}
export const useBranchCounters = (branch: number | undefined) =>
  useQuery({ queryKey: ["counters", branch ?? 0], queryFn: () => api.branchCounters(branch as number), enabled: branch !== undefined, retry: false });

export const useBillable = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["billable", patient], queryFn: () => api.billable(patient), enabled, retry: false });
export const usePatientStatement = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["statement", patient], queryFn: () => api.patientStatement(patient), enabled, retry: false });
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

/** The refund queue: what waits on the reviewer, and what waits on the desk (rule 39). */
export const useRefundQueue = (enabled: boolean, q: api.RefundQuery = {}) =>
  useQuery({ queryKey: ["refunds", q], queryFn: () => api.refundRequests(q), enabled, retry: false });

export function useRefundActions() {
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["refunds"] });
    qc.invalidateQueries({ queryKey: ["invoice"] });
    qc.invalidateQueries({ queryKey: ["invoices"] });
    qc.invalidateQueries({ queryKey: ["shift"] });
    qc.invalidateQueries({ queryKey: ["receipt"] });
  };
  const ask = useMutation<RefundRequestRow, ApiError, { payment: number; amount: string; reason: string }>({
    mutationFn: api.requestRefund,
    onSettled: done,
  });
  const decide = useMutation<RefundRequestRow, ApiError, { id: number; decision: "approve" | "reject"; note?: string }>({
    mutationFn: ({ id, ...b }) => api.decideRefund(id, b),
    onSettled: done,
  });
  const pay = useMutation<RefundRequestRow, ApiError, number>({ mutationFn: api.payRefund, onSettled: done });
  const cancel = useMutation<RefundRequestRow, ApiError, { id: number; note: string }>({
    mutationFn: ({ id, note }) => api.cancelRefund(id, note),
    onSettled: done,
  });
  const voucher = useMutation<RefundRequestRow, ApiError, number>({ mutationFn: api.markVoucherPrinted, onSettled: done });
  return { ask, decide, pay, cancel, voucher };
}
