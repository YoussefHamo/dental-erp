/** Mirrors apps/patients/api/serializers.py (patient_out, patient_row) and the duplicate 409. */
export type Gender = "male" | "female";

export interface PatientRow {
  id: number;
  file_number: string;
  full_name: string;
  branch: { id: number; code: string };
  phone: string;
  age: number | null;
  gender: Gender;
  /** Company name for a corporate patient, else null. */
  company_name: string | null;
}

export interface Patient extends PatientRow {
  phone_raw: string;
  phone2: string;
  phone2_raw: string;
  national_id: string | null;
  birth_date: string | null;
  address: string;
  source: string;
  family_of: number | null;
  payer_type: "cash" | "corporate";
  company: { id: number; name: string; is_active: boolean; kind?: "percent" | "price_list" } | null;
  medical_card_number: string;
  coverage_percent: string;
  has_medical_alerts: boolean;
  can_read_medical: boolean;
  /** Medical block: present only with patients.medical. */
  allergies?: string;
  chronic_conditions?: string;
  current_medication?: string;
  is_pregnant?: boolean | null;
  is_smoker?: boolean | null;
  medical_notes?: string;
  /** Admin notes: present only with patients.write. */
  notes?: string;
  created_at: string;
  updated_at: string;
}

export interface PatientPage {
  results: PatientRow[];
  next: string | null;
  previous: string | null;
  other_branches: string[];
}

export interface DuplicateMatch {
  id: number;
  file_number: string;
  full_name: string;
  phone: string;
  branch: string;
  matched_on: string[];
}

export interface DuplicateDetails {
  matches: DuplicateMatch[];
  found_in_other_branches: { branch: string; matched_on: string[] }[];
  can_override: boolean;
}

export type PatientPayload = Partial<
  Omit<
    Patient,
    | "id" | "file_number" | "branch" | "phone" | "phone2" | "age" | "family_of" | "company"
    | "company_name" | "created_at" | "updated_at"
  >
> & {
  branch?: number;
  family_of?: number | null;
  shared_phone_confirmed?: boolean;
  company?: number | null;
  payer_change_reason?: string;
};
