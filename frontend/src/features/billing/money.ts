import { toWesternDigits } from "../../lib/format";

/** The API speaks EGP strings ("850.00"). Display adds thousands separators; nothing here is a float. */
export function formatEgp(value: string): string {
  const neg = value.startsWith("-");
  const [whole = "0", cents = "00"] = (neg ? value.slice(1) : value).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${neg ? "-" : ""}${grouped}.${cents.padEnd(2, "0")}`;
}

export function toPiasters(value: string): number {
  const neg = value.startsWith("-");
  const [whole, cents = ""] = (neg ? value.slice(1) : value).split(".");
  const n = Number(whole) * 100 + Number(cents.padEnd(2, "0").slice(0, 2));
  return neg ? -n : n;
}

export function fromPiasters(pt: number): string {
  const neg = pt < 0;
  const abs = Math.abs(pt);
  return `${neg ? "-" : ""}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

/** What a cashier typed ("2,000.5", Arabic digits allowed) as an API amount, or null if invalid. */
export function parseAmountInput(raw: string): string | null {
  const s = toWesternDigits(raw).replace(/[,\s]/g, "").replace("٫", ".");
  if (!/^[0-9]{1,12}(\.[0-9]{1,2})?$/.test(s)) return null;
  const [w, c = ""] = s.split(".");
  return `${w}.${c.padEnd(2, "0")}`;
}
