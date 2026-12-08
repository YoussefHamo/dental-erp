import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import {
  addCompanyPrice,
  approvalKeys,
  cancelApproval,
  claimKeys,
  companyKeys,
  createClaimBatch,
  createCompany,
  decideApproval,
  fetchApprovals,
  fetchClaimBatch,
  fetchClaimBatches,
  fetchCompanies,
  fetchCompanyPrices,
  requestApproval,
  settleClaimBatch,
  settleClaimLine,
  submitClaimBatch,
  updateCompany,
} from "./api";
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

export const useCompanies = (enabled = true) =>
  useQuery<Company[], ApiError>({ queryKey: companyKeys.all, queryFn: fetchCompanies, enabled, retry: false });

export function useSaveCompany(id?: number) {
  const qc = useQueryClient();
  return useMutation<Company, ApiError, CompanyBody>({
    mutationFn: (body) => (id === undefined ? createCompany(body) : updateCompany(id, body)),
    onSuccess: () => void qc.invalidateQueries({ queryKey: companyKeys.all }),
  });
}

export const useCompanyPrices = (id: number | undefined) =>
  useQuery<CompanyPriceRow[], ApiError>({
    queryKey: companyKeys.prices(id ?? 0),
    queryFn: () => fetchCompanyPrices(id as number),
    enabled: id !== undefined,
    retry: false,
  });

export function useAddCompanyPrice(id: number) {
  const qc = useQueryClient();
  return useMutation<{ id: number; amount: string }, ApiError, CompanyPriceBody>({
    mutationFn: (body) => addCompanyPrice(id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: companyKeys.prices(id) }),
  });
}

export const useApprovals = (status: string | undefined, enabled = true) =>
  useQuery<ApprovalRow[], ApiError>({
    queryKey: approvalKeys.list(status),
    queryFn: () => fetchApprovals({ status }),
    enabled,
    retry: false,
  });

export const useClaimBatches = (company: number | undefined, enabled = true) =>
  useQuery<ClaimBatchRow[], ApiError>({
    queryKey: claimKeys.list(company),
    queryFn: () => fetchClaimBatches(company),
    enabled,
    retry: false,
  });

/** One patient's approvals, so the chart's procedures table can show why an entry was rejected. */
export const usePatientApprovals = (patient: number, enabled = true) =>
  useQuery<ApprovalRow[], ApiError>({
    queryKey: approvalKeys.patient(patient),
    queryFn: () => fetchApprovals({ patient }),
    enabled,
    retry: false,
  });

export function useRequestApproval() {
  const qc = useQueryClient();
  return useMutation<ApprovalRow, ApiError, { entry: number; reason?: string }>({
    mutationFn: ({ entry, reason }) => requestApproval(entry, reason ? { reason } : {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: approvalKeys.all }),
  });
}

export function useDecideApproval(id: number) {
  const qc = useQueryClient();
  return useMutation<ApprovalRow, ApiError, ApprovalDecisionBody>({
    mutationFn: (body) => decideApproval(id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: approvalKeys.all }),
  });
}

export function useCancelApproval(id: number) {
  const qc = useQueryClient();
  return useMutation<ApprovalRow, ApiError, void>({
    mutationFn: () => cancelApproval(id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: approvalKeys.all }),
  });
}

export const useClaimBatch = (id: number | null) =>
  useQuery<ClaimBatchDetail, ApiError>({
    queryKey: claimKeys.one(id ?? 0),
    queryFn: () => fetchClaimBatch(id as number),
    enabled: id !== null,
    retry: false,
  });

function useClaimInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: claimKeys.all });
  };
}

export function useCreateClaimBatch() {
  const invalidate = useClaimInvalidate();
  return useMutation<ClaimBatchRow, ApiError, ClaimBatchBody>({
    mutationFn: createClaimBatch,
    onSuccess: invalidate,
  });
}

export function useSubmitClaimBatch(id: number) {
  const invalidate = useClaimInvalidate();
  return useMutation<ClaimBatchRow, ApiError, void>({
    mutationFn: () => submitClaimBatch(id),
    onSuccess: invalidate,
  });
}

export function useSettleClaimBatch(id: number) {
  const invalidate = useClaimInvalidate();
  return useMutation<ClaimBatchRow, ApiError, ClaimSettleBody>({
    mutationFn: (body) => settleClaimBatch(id, body),
    onSuccess: invalidate,
  });
}

export function useSettleClaimLine(id: number) {
  const invalidate = useClaimInvalidate();
  return useMutation<ClaimLine, ApiError, ClaimLineSettleBody>({
    mutationFn: (body) => settleClaimLine(id, body),
    onSuccess: invalidate,
  });
}
