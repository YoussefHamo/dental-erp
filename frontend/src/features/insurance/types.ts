/** Mirrors apps/insurance/api (company_out, prices). Full fields need companies.read. */
export type CompanyKind = "percent" | "price_list";

export interface Company {
  id: number;
  name: string;
  is_active: boolean;
  kind?: CompanyKind;
  share_percent?: string | null;
  contract_start?: string | null;
  contract_end?: string | null;
  contact?: string;
}

export interface CompanyPriceRow {
  id: number;
  procedure: { id: number; name_ar: string };
  branch: { id: number; code: string };
  grade: string;
  amount: string;
  effective_from: string;
}

export interface CompanyBody {
  name?: string;
  is_active?: boolean;
  kind?: CompanyKind;
  share_percent?: string | null;
  contract_start?: string | null;
  contract_end?: string | null;
  contact?: string;
}

export interface CompanyPriceBody {
  procedure: number;
  branch: number;
  grade: string;
  amount: string;
  effective_from: string;
}
