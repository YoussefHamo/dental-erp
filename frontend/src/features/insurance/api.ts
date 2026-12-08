import { http } from "../../lib/http";
import type {
  ApprovalDecisionBody,
  ApprovalRow,
  ClaimBatchBody,
  ClaimBatchDetail,
  ClaimBatchRow,
  ClaimLine,
  ClaimLineSettleBody,
  ClaimSettleBody,
  Company,
  CompanyBody,
  CompanyPriceBody,
  CompanyPriceRow,
} from "./types";

export const companyKeys = {
  all: ["companies"] as const,
  prices: (id: number) => ["companies", id, "prices"] as const,
};

export const fetchCompanies = () => http.get<Company[]>("/companies/");
export const createCompany = (body: CompanyBody) => http.post<Company>("/companies/", body);
export const updateCompany = (id: number, body: CompanyBody) => http.patch<Company>(`/companies/${id}/`, body);
export const fetchCompanyPrices = (id: number) => http.get<CompanyPriceRow[]>(`/companies/${id}/prices/`);
export const addCompanyPrice = (id: number, body: CompanyPriceBody) =>
  http.post<{ id: number; amount: string }>(`/companies/${id}/prices/`, body);

export const approvalKeys = {
  all: ["approvals"] as const,
  list: (status: string | undefined) => ["approvals", status ?? "all"] as const,
  patient: (patient: number) => ["approvals", "patient", patient] as const,
};

export const fetchApprovals = (query: { status?: string; patient?: number } = {}) => {
  const qs = new URLSearchParams();
  if (query.status) qs.set("status", query.status);
  if (query.patient !== undefined) qs.set("patient", String(query.patient));
  const tail = qs.toString();
  return http.get<ApprovalRow[]>(tail ? `/approvals/?${tail}` : "/approvals/");
};

export const requestApproval = (entry: number, body: { reason?: string } = {}) =>
  http.post<ApprovalRow>(`/chart/entries/${entry}/approval/`, body);

export const decideApproval = (id: number, body: ApprovalDecisionBody) =>
  http.post<ApprovalRow>(`/approvals/${id}/decide/`, body);

export const cancelApproval = (id: number, body: { reason?: string } = {}) =>
  http.post<ApprovalRow>(`/approvals/${id}/cancel/`, body);
export const claimKeys = {
  all: ["claims"] as const,
  list: (company: number | undefined) => ["claims", company ?? "all"] as const,
  one: (id: number) => ["claims", "one", id] as const,
};

export const fetchClaimBatches = (company?: number) =>
  http.get<ClaimBatchRow[]>(company ? `/claims/?company=${company}` : "/claims/");

export const fetchClaimBatch = (id: number) => http.get<ClaimBatchDetail>(`/claims/${id}/`);

export const createClaimBatch = (body: ClaimBatchBody) => http.post<ClaimBatchRow>("/claims/", body);

export const submitClaimBatch = (id: number) => http.post<ClaimBatchRow>(`/claims/${id}/submit/`, {});

export const settleClaimBatch = (id: number, body: ClaimSettleBody) =>
  http.post<ClaimBatchRow>(`/claims/${id}/settle/`, body);

/** The company answers one line, and the patient carries what it does not pay (Youssef, 7 Dec). */
export const settleClaimLine = (id: number, body: ClaimLineSettleBody) =>
  http.post<ClaimLine>(`/claims/lines/${id}/settle/`, body);
