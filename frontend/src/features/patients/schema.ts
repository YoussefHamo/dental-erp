import { z } from "zod";

import { t } from "../../i18n";
import { toWesternDigits } from "../../lib/format";
import { ageFrom, dmyToIso, localToday, normalizePhone, parseNationalId } from "./validation";

const text = (max: number) => z.string().trim().max(max);

export const CARD_RE = /^[A-Za-z0-9-]{4,30}$/;
/** Same as the server: digits to Latin, spaces dropped; the letters must already be Latin. */
export const normalizeCard = (s: string) => toWesternDigits(s).replace(/\s+/g, "");

/** A coverage percent as the API takes it, or null when it is not a percent between 0 and 100. */
export function percentValue(raw: string): string | null {
  const clean = toWesternDigits(raw).trim().replace(/%$/, "").trim();
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(clean)) return null;
  return Number(clean) <= 100 ? clean : null;
}

/** Demographics: mirrors backend `_check` (apps/patients/services/patients.py). */
export const demographicsSchema = z
  .object({
    full_name: text(120),
    phone_raw: text(40),
    phone2_raw: text(40),
    national_id: text(20),
    birth_date: z.string(),
    gender: z.string(),
    address: text(300),
    source: text(120),
    corporate: z.boolean(),
    company: z.string(),
    medical_card_number: z.string().max(60),
    coverage_percent: z.string().max(6),
    payer_change_reason: z.string().max(300),
  })
  .superRefine((v, ctx) => {
    const issue = (path: string, message: string) => ctx.addIssue({ code: "custom", path: [path], message });
    const name = v.full_name.split(/\s+/).filter(Boolean);
    if (!v.full_name) issue("full_name", t("patients.err.required"));
    else if (name.length < 2 || v.full_name.length < 3) issue("full_name", t("patients.err.name"));
    if (!v.phone_raw) issue("phone_raw", t("patients.err.required"));
    else if (!normalizePhone(v.phone_raw)) issue("phone_raw", t("patients.err.phone"));
    if (v.phone2_raw) {
      const second = normalizePhone(v.phone2_raw, true);
      if (!second) issue("phone2_raw", t("patients.err.phone2"));
      else if (second === normalizePhone(v.phone_raw)) issue("phone2_raw", t("patients.err.phone2_same"));
    }
    if (v.corporate) {
      if (!v.company) issue("company", t("patients.err.company"));
      else if (!CARD_RE.test(normalizeCard(v.medical_card_number))) issue("medical_card_number", t("patients.err.card"));
      if (v.coverage_percent.trim() && percentValue(v.coverage_percent) === null) {
        issue("coverage_percent", t("patients.err.coverage"));
      }
    }
    if (v.gender !== "male" && v.gender !== "female") issue("gender", t("patients.err.required"));
    const birthIso = v.birth_date ? dmyToIso(v.birth_date) : "";
    if (v.birth_date) {
      if (birthIso === null) issue("birth_date", t("patients.err.birth_format"));
      else if (birthIso < "1900-01-01" || birthIso > localToday()) {
        issue("birth_date", t("patients.err.birth_date"));
      }
    }
    if (v.national_id) {
      const info = parseNationalId(v.national_id);
      if (!info) issue("national_id", t("patients.err.national_id"));
      else {
        if (birthIso && birthIso !== info.birthDate) issue("birth_date", t("patients.err.nid_birth"));
        if ((v.gender === "male" || v.gender === "female") && v.gender !== info.gender) {
          issue("gender", t("patients.err.nid_gender"));
        }
      }
    }
  });

export type DemographicsValues = z.infer<typeof demographicsSchema>;

export const emptyDemographics: DemographicsValues = {
  full_name: "", phone_raw: "", phone2_raw: "", national_id: "", birth_date: "", gender: "",
  address: "", source: "", corporate: false, company: "", medical_card_number: "",
  coverage_percent: "100", payer_change_reason: "",
};

/** Form strings to the API shape: blanks become null where the API distinguishes them. */
export function demographicsPayload(v: Partial<DemographicsValues>, all?: DemographicsValues) {
  const out: Record<string, unknown> = { ...v };
  for (const k of ["corporate", "company", "medical_card_number", "coverage_percent", "payer_change_reason"]) delete out[k];
  if ("corporate" in v || "company" in v || "medical_card_number" in v || "coverage_percent" in v) {
    const p = all ?? (v as DemographicsValues);
    out.payer_type = p.corporate ? "corporate" : "cash";
    out.company = p.corporate ? Number(p.company) : null;
    out.medical_card_number = p.corporate ? normalizeCard(p.medical_card_number) : "";
    // A blank card reads as the full 100%; a wrong value goes to the server, which refuses it.
    if (p.corporate) {
      out.coverage_percent = percentValue(p.coverage_percent) ?? (p.coverage_percent.trim() || "100");
    }
    else delete out.coverage_percent;
    if (p.payer_change_reason.trim()) out.payer_change_reason = p.payer_change_reason.trim();
  }
  if ("national_id" in v) out.national_id = v.national_id ? toWesternDigits(v.national_id) : null;
  if ("birth_date" in v) out.birth_date = v.birth_date ? dmyToIso(v.birth_date) : null;
  return out;
}

export const medicalSchema = z.object({
  allergies: text(2000),
  chronic_conditions: text(2000),
  current_medication: text(2000),
  is_pregnant: z.enum(["", "yes", "no"]),
  is_smoker: z.enum(["", "yes", "no"]),
  medical_notes: text(4000),
});
export type MedicalValues = z.infer<typeof medicalSchema>;

export const triToApi = (v: string): boolean | null => (v === "yes" ? true : v === "no" ? false : null);
export const triFromApi = (v: boolean | null): "" | "yes" | "no" => (v === null ? "" : v ? "yes" : "no");

export const notesSchema = z.object({ notes: text(4000) });
export type NotesValues = z.infer<typeof notesSchema>;

export { ageFrom };
