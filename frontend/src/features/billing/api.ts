import { http } from "../../lib/http";
import type { Advance, BillPaper, BillableEntry, CatalogueItem, Counter, Invoice, InvoiceBody, InvoiceRow, Method, PatientStatement, Receipt, RefundRequestRow, Shift, ShiftList } from "./types";

export const catalogue = (branch: number, doctor: number, patient?: number) =>
  http.get<CatalogueItem[]>(`/billing/procedures/?branch=${branch}&doctor=${doctor}${patient ? `&patient=${patient}` : ""}`);
/** Every procedure with no price: for pickers (the owner adding a company price). */
export const catalogueAll = (branch: number) => http.get<CatalogueItem[]>(`/billing/procedures/?branch=${branch}`);
/** What the list is asking for. The money question is the server's: it knows which bills still
 * owe money and which counter a bill was rung up at (Youssef, 6 Dec). */
export interface InvoiceListQuery {
  shift?: number;
  status?: string;
  unpaid?: boolean;
  counter?: number;
  limit?: number;
}

export const listInvoices = (branch: number, q: InvoiceListQuery = {}) => {
  const p = new URLSearchParams({ branch: String(branch), limit: String(q.limit ?? 50) });
  if (q.shift) p.set("shift", String(q.shift));
  if (q.status) p.set("status", q.status);
  if (q.unpaid) p.set("unpaid", "1");
  if (q.counter) p.set("counter", String(q.counter));
  return http.get<InvoiceRow[]>(`/invoices/?${p.toString()}`);
};
export const listPatientInvoices = (patient: number) => http.get<InvoiceRow[]>(`/invoices/?patient=${patient}&limit=200`);
export const getInvoice = (id: number) => http.get<Invoice>(`/invoices/${id}/`);
export const createInvoice = (b: InvoiceBody & { patient: number }) => http.post<Invoice>("/invoices/", b);
export const updateInvoice = (id: number, b: InvoiceBody) => http.put<Invoice>(`/invoices/${id}/`, b);
export const deleteDraft = (id: number) => http.delete<void>(`/invoices/${id}/`);
export const issueInvoice = (id: number) => http.post<Invoice>(`/invoices/${id}/issue/`, {});
export const voidInvoice = (id: number, reason: string) => http.post<Invoice>(`/invoices/${id}/void/`, { reason });
export const takePayment = (id: number, b: { method: Method; amount: string; reference?: string; payer_name?: string; note?: string }) =>
  http.post<Invoice>(`/invoices/${id}/payments/`, b);
export interface RefundQuery { patient?: number; invoice?: number; status?: string; mine?: boolean }
export const refundRequests = (p: RefundQuery = {}) => {
  const q = new URLSearchParams();
  if (p.patient) q.set("patient", String(p.patient));
  if (p.invoice) q.set("invoice", String(p.invoice));
  if (p.status) q.set("status", p.status);
  if (p.mine) q.set("mine", "1");
  return http.get<{ results: RefundRequestRow[] }>(`/refund-requests/?${q.toString()}`);
};
export const requestRefund = (b: { payment: number; amount: string; reason: string }) =>
  http.post<RefundRequestRow>("/refund-requests/new/", b);
export const decideRefund = (id: number, b: { decision: "approve" | "reject"; note?: string }) =>
  http.post<RefundRequestRow>(`/refund-requests/${id}/decide/`, b);
export const payRefund = (id: number) => http.post<RefundRequestRow>(`/refund-requests/${id}/pay/`, {});
export const cancelRefund = (id: number, note: string) =>
  http.post<RefundRequestRow>(`/refund-requests/${id}/cancel/`, { note });
/** The signed paper came out of the printer: the row behind the voucher in the drawer. */
export const markVoucherPrinted = (id: number) =>
  http.post<RefundRequestRow>(`/refund-requests/${id}/voucher/`, {});
export const setPlan = (id: number, parts: { due_date: string; amount: string }[]) =>
  http.put<Invoice>(`/invoices/${id}/installments/`, { parts });
/** One bill's own paper: the statement's charge row prints it (Main, 8 Dec). */
export const getBill = (id: number) => http.get<BillPaper>(`/invoices/${id}/bill/`);
export const getReceipt = (id: number, payment?: number) =>
  http.get<Receipt>(`/invoices/${id}/receipt/${payment ? `?payment=${payment}` : ""}`);
export const currentShift = (branch: number) => http.get<Shift | null>(`/shifts/current/?branch=${branch}`);
export const getShift = (id: number) => http.get<Shift>(`/shifts/${id}/`);
export const openShift = (b: { branch: number; opening_float: string; counter?: number | null }) =>
  http.post<Shift>("/shifts/", b);

/** The branch's counters, for the shift picker and the invoice list's switcher. Each one says
 * whether a drawer is open on it and who stands there, so the switcher can read "كاونتر 1 · منى". */
export const branchCounters = (branch: number) => http.get<Counter[]>(`/counters/?branch=${branch}`);
export const closeShift = (id: number, b: { counted_cash: string; note: string; override_reason?: string }) =>
  http.post<Shift>(`/shifts/${id}/close/`, b);
export interface ShiftQuery { branch?: number; date_from?: string; date_to?: string; state?: "open" | "pending" | "reviewed"; limit?: number }
export const listShifts = (p: ShiftQuery) => {
  const q = new URLSearchParams();
  if (p.branch) q.set("branch", String(p.branch));
  if (p.date_from) q.set("date_from", p.date_from);
  if (p.date_to) q.set("date_to", p.date_to);
  if (p.state) q.set("state", p.state);
  if (p.limit) q.set("limit", String(p.limit));
  return http.get<ShiftList>(`/shifts/?${q.toString()}`);
};
export const reviewShift = (id: number, note: string) => http.post<Shift>(`/shifts/${id}/review/`, { note });
export const billable = (patient: number) => http.get<BillableEntry[]>(`/patients/${patient}/billable/`);
export const invoiceFromCompleted = (patient: number, entries: number[], notes = "") =>
  http.post<Invoice>("/invoices/from-completed/", { patient, entries, notes });
export const listAdvances = (patient: number) => http.get<Advance[]>(`/advances/?patient=${patient}`);
export const takeAdvance = (b: { patient: number; method: Method; amount: string; reference?: string; note?: string }) =>
  http.post<Advance>("/advances/", b);

/** One patient's statement: every movement on his account with the balance after it. */
export const patientStatement = (patient: number) => http.get<PatientStatement>(`/patients/${patient}/statement/`);
