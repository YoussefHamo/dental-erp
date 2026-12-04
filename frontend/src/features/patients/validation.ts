/** Client-side mirror of backend apps/patients/normalize.py. The server is the authority; this
 *  only gives the receptionist an answer before the round trip. Nothing is repaired silently. */
import { toWesternDigits } from "../../lib/format";

const MOBILE = /^1[0125]\d{8}$/;
const LANDLINE = /^[2-9]\d{7,8}$/;

/** Canonical +20XXXXXXXXXX, or null when it is not an Egyptian number. */
export function normalizePhone(raw: string, allowLandline = false): string | null {
  const text = toWesternDigits(raw).trim();
  if (!/^[+\d\s\-().]+$/.test(text)) return null;
  let digits = text.replace(/\D/g, "");
  let national: string;
  if (text.startsWith("+") || digits.startsWith("00")) {
    if (digits.startsWith("00")) digits = digits.slice(2);
    if (!digits.startsWith("20")) return null;
    national = digits.slice(2);
  } else if (digits.startsWith("0")) {
    national = digits.slice(1);
  } else if (digits.startsWith("20") && digits.length >= 11) {
    national = digits.slice(2);
  } else {
    return null;
  }
  if (MOBILE.test(national) || (allowLandline && LANDLINE.test(national))) return `+20${national}`;
  return null;
}

const GOVERNORATES = new Set([
  "01", "02", "03", "04", "11", "12", "13", "14", "15", "16", "17", "18", "19", "21", "22", "23",
  "24", "25", "26", "27", "28", "29", "31", "32", "33", "34", "35", "88",
]);

export interface NationalIdInfo {
  birthDate: string; // YYYY-MM-DD
  gender: "male" | "female";
}

/** Structure only (century, real date, governorate); the check digit is not verified. */
export function parseNationalId(raw: string): NationalIdInfo | null {
  const v = toWesternDigits(raw).trim();
  if (!/^\d{14}$/.test(v)) return null;
  const century = v[0] === "2" ? 1900 : v[0] === "3" ? 2000 : 0;
  if (!century) return null;
  const y = century + Number(v.slice(1, 3));
  const m = Number(v.slice(3, 5));
  const d = Number(v.slice(5, 7));
  const date = new Date(Date.UTC(y, m - 1, d));
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== m - 1 || date.getUTCDate() !== d) {
    return null;
  }
  if (!GOVERNORATES.has(v.slice(7, 9))) return null;
  const iso = `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  return { birthDate: iso, gender: Number(v[12]) % 2 === 1 ? "male" : "female" };
}

export function ageFrom(birthDate: string | null, today = new Date()): number | null {
  if (!birthDate) return null;
  const [y, m, d] = birthDate.split("-").map(Number);
  if (!y || !m || !d) return null;
  let age = today.getFullYear() - y;
  if (today.getMonth() + 1 < m || (today.getMonth() + 1 === m && today.getDate() < d)) age -= 1;
  return age;
}

/** Local calendar date (the user's own clock) as YYYY-MM-DD. toISOString() would be UTC and
 *  reject today's date for two hours after midnight in Cairo. */
export function localToday(now = new Date()): string {
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${m}-${d}`;
}

/** "1992-03-14" to "14/03/1992". Dates are never shown in US order. */
export function isoToDmy(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

/** "14/03/1992" to "1992-03-14", or null when it is not a real calendar date. */
export function dmyToIso(text: string): string | null {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(toWesternDigits(text).trim());
  if (!m) return null;
  const [d, mo, y] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const date = new Date(Date.UTC(y, mo - 1, d));
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== mo - 1 || date.getUTCDate() !== d) return null;
  return `${y}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Typing aid: 14031992 becomes 14/03/1992 as the digits arrive. Never repairs a wrong date. */
export function maskDmy(input: string): string {
  const digits = toWesternDigits(input).replace(/\D/g, "").slice(0, 8);
  const parts = [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4, 8)].filter(Boolean);
  return parts.join("/");
}

/** Canonical +20 number to the local form people type and read: 0100 274 8815. Landlines and
 *  anything else are shown as stored. */
export function formatPhone(canonical: string | null | undefined): string {
  const m = /^\+20(1[0125]\d)(\d{3})(\d{4})$/.exec(canonical ?? "");
  return m ? `0${m[1]} ${m[2]} ${m[3]}` : (canonical ?? "");
}
