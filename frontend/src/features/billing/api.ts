import { http } from "../../lib/http";
import type { Advance, BillableEntry, CatalogueItem, Invoice, InvoiceBody, InvoiceRow, Method, Receipt, Shift, ShiftList } from "./types";

export const catalogue = (branch: number, doctor: number, patient?: number) =>
  http.get<CatalogueItem[]>(`/billing/procedures/?branch=${branch}&doctor=${doctor}${patient ? `&patient=${patient}` : ""}`);
/** Every procedure with no price: for pickers (the owner adding a company price). */
export const catalogueAll = (branch: number) => http.get<CatalogueItem[]>(`/billing/procedures/?branch=${branch}`);
export const listInvoices = (branch: number, shift?: number, status?: string) =>
  http.get<InvoiceRow[]>(
    `/invoices/?branch=${branch}${shift ? `&shift=${shift}` : ""}${status ? `&status=${status}` : ""}`,
  );
export const listPatientInvoices = (patient: number) => http.get<InvoiceRow[]>(`/invoices/?patient=${patient}&limit=200`);
export const getInvoice = (id: number) => http.get<Invoice>(`/invoices/${id}/`);
export const createInvoice = (b: InvoiceBody & { patient: number }) => http.post<Invoice>("/invoices/", b);
export const updateInvoice = (id: number, b: InvoiceBody) => http.put<Invoice>(`/invoices/${id}/`, b);
export const deleteDraft = (id: number) => http.delete<void>(`/invoices/${id}/`);
export const issueInvoice = (id: number) => http.post<Invoice>(`/invoices/${id}/issue/`, {});
export const voidInvoice = (id: number, reason: string) => http.post<Invoice>(`/invoices/${id}/void/`, { reason });
export const takePayment = (id: number, b: { method: Method; amount: string; reference?: string; payer_name?: string; note?: string }) =>
  http.post<Invoice>(`/invoices/${id}/payments/`, b);
export const refundPayment = (id: number, b: { amount: string; reason: string }) =>
  http.post<Invoice>(`/payments/${id}/refund/`, b);
export const setPlan = (id: number, parts: { due_date: string; amount: string }[]) =>
  http.put<Invoice>(`/invoices/${id}/installments/`, { parts });
export const getReceipt = (id: number, payment?: number) =>
  http.get<Receipt>(`/invoices/${id}/receipt/${payment ? `?payment=${payment}` : ""}`);
export const currentShift = (branch: number) => http.get<Shift | null>(`/shifts/current/?branch=${branch}`);
export const getShift = (id: number) => http.get<Shift>(`/shifts/${id}/`);
export const openShift = (b: { branch: number; opening_float: string }) => http.post<Shift>("/shifts/", b);
export const closeShift = (id: number, b: { counted_cash: string; note: string }) =>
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
