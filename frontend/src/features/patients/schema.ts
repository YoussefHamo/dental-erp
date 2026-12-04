import { z } from "zod";

import { t } from "../../i18n";
import { toWesternDigits } from "../../lib/format";
import { ageFrom, dmyToIso, localToday, normalizePhone, parseNationalId } from "./validation";

const text = (max: number) => z.string().trim().max(max);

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
  address: "", source: "",
};

/** Form strings to the API shape: blanks become null where the API distinguishes them. */
export function demographicsPayload(v: Partial<DemographicsValues>) {
  const out: Record<string, unknown> = { ...v };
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
