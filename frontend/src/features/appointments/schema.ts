import { z } from "zod";

import { t } from "../../i18n";
import { ALLOWED_DURATIONS } from "./types";

const ARABIC_TO_ASCII: Record<string, string> = {
  "٠": "0",
  "١": "1",
  "٢": "2",
  "٣": "3",
  "٤": "4",
  "٥": "5",
  "٦": "6",
  "٧": "7",
  "٨": "8",
  "٩": "9",
};

export function normalizeEgyptianMobile(raw: string): string | null {
  const mapped = raw
    .trim()
    .split("")
    .map((ch) => ARABIC_TO_ASCII[ch] ?? ch)
    .join("")
    .replace(/[\s\-()]+/g, "");
  let local = mapped;
  if (mapped.startsWith("+20")) local = "0" + mapped.slice(3);
  else if (mapped.startsWith("0020")) local = "0" + mapped.slice(4);
  else if (mapped.startsWith("20") && mapped.length === 12) local = "0" + mapped.slice(2);
  return /^01[0125]\d{8}$/.test(local) ? "+2" + local : null;
}

export const quickPatientSchema = z.object({
  full_name: z.string().trim().min(2, t("shortName")).max(200),
  phone: z
    .string()
    .trim()
    .refine((val) => normalizeEgyptianMobile(val) !== null, { message: t("invalidPhone") }),
});

export type QuickPatientValues = z.infer<typeof quickPatientSchema>;

const allowedDurSet = new Set<number>(ALLOWED_DURATIONS);

export const bookingSchema = z.object({
  patient: z.number().int().positive({ message: t("requiredField") }),
  doctor: z.number().int().positive({ message: t("requiredField") }),
  clinic: z.number().int().positive().nullable(),
  date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, t("requiredField")),
  start_minutes: z.number().int().min(0).max(1425),
  duration_minutes: z
    .number()
    .int()
    .refine((d) => allowedDurSet.has(d), { message: t("requiredField") }),
  notes: z.string().max(1000),
});

export type BookingFormValues = z.infer<typeof bookingSchema>;

export const waitlistSchema = z.object({
  patient: z.number().int().positive({ message: t("requiredField") }),
  doctor: z.number().int().positive().nullable(),
  duration_minutes: z
    .number()
    .int()
    .refine((d) => allowedDurSet.has(d), { message: t("requiredField") }),
  notes: z.string().max(1000),
});

export type WaitlistFormValues = z.infer<typeof waitlistSchema>;
