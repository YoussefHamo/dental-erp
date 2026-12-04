import { http } from "../../lib/http";
import type { Company, CompanyBody, CompanyPriceBody, CompanyPricePage } from "./types";

export const companyKeys = {
  all: ["companies"] as const,
  prices: (id: number) => ["companies", id, "prices"] as const,
};

export const fetchCompanies = () => http.get<Company[]>("/companies/");
export const createCompany = (body: CompanyBody) => http.post<Company>("/companies/", body);
export const updateCompany = (id: number, body: CompanyBody) => http.patch<Company>(`/companies/${id}/`, body);
export const PRICE_LIMIT = 1000;
export const fetchCompanyPrices = (id: number) =>
  http.get<CompanyPricePage>(`/companies/${id}/prices/?limit=${PRICE_LIMIT}`);
export const addCompanyPrice = (id: number, body: CompanyPriceBody) =>
  http.post<{ id: number; amount: string }>(`/companies/${id}/prices/`, body);
