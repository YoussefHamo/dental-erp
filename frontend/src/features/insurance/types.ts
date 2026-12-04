/** Mirrors apps/insurance/api (company_out, prices). Full fields need companies.read. */
export interface Company {
  id: number;
  name: string;
  is_active: boolean;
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

export interface CompanyPricePage { count: number; limit: number; offset: number; results: CompanyPriceRow[] }

export interface CompanyBody {
  name?: string;
  is_active?: boolean;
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
