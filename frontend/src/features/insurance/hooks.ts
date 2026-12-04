import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { addCompanyPrice, companyKeys, createCompany, fetchCompanies, fetchCompanyPrices, updateCompany } from "./api";
import type { Company, CompanyBody, CompanyPriceBody, CompanyPricePage } from "./types";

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
  useQuery<CompanyPricePage, ApiError>({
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
