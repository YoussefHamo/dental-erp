/** Pure Africa/Cairo timezone helpers (DST-safe for spring-forward & fall-back). */

const CAIRO_TZ = "Africa/Cairo";

const ymdFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: CAIRO_TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

const hmFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: CAIRO_TZ,
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function todayCairo(): string {
  return ymdFormatter.format(new Date());
}

export function shiftCairoDate(ymd: string, deltaDays: number): string {
  const [yStr, mStr, dStr] = ymd.split("-");
  const dt = new Date(Date.UTC(Number(yStr), Number(mStr) - 1, Number(dStr) + deltaDays));
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

/** Return Python weekday (0=Monday .. 6=Sunday) for a YYYY-MM-DD date string. */
export function weekdayOfYmd(ymd: string): number {
  const [yStr, mStr, dStr] = ymd.split("-");
  const jsDay = new Date(Date.UTC(Number(yStr), Number(mStr) - 1, Number(dStr))).getUTCDay();
  return (jsDay + 6) % 7;
}

export function timeStringToMinutes(value: string | null | undefined, isClose = false): number {
  if (!value) return isClose ? 1440 : 0;
  const parts = value.split(":");
  const h = Number(parts[0] ?? 0);
  const m = Number(parts[1] ?? 0);
  if (isClose && h === 0 && m === 0) return 1440;
  return h * 60 + m;
}

export function formatMinutes12h(minutes: number): string {
  const wrapped = ((minutes % 1440) + 1440) % 1440;
  const h24 = Math.floor(wrapped / 60);
  const m = String(wrapped % 60).padStart(2, "0");
  const period = h24 >= 12 ? "م" : "ص";
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${m} ${period}`;
}

export function formatMinutes24h(minutes: number): string {
  const clamped = Math.max(0, Math.min(1440, minutes));
  if (clamped === 1440) return "00:00";
  const h = String(Math.floor(clamped / 60)).padStart(2, "0");
  const m = String(clamped % 60).padStart(2, "0");
  return `${h}:${m}`;
}

function cairoParts(date: Date): { ymd: string; minutes: number } {
  const ymd = ymdFormatter.format(date);
  const hm = hmFormatter.format(date);
  const [hRaw, mRaw] = hm.split(":");
  const h = Number(hRaw) % 24;
  return { ymd, minutes: h * 60 + Number(mRaw) };
}

/**
 * Convert a local Cairo wall-clock slot (ymd, minutes since midnight) to a UTC ISO string.
 * Returns null if the wall-clock time does not exist (spring-forward DST gap, e.g. 2026-04-24 00:00-00:59).
 * On fall-back duplicate hour (e.g. 2026-10-29), resolves to the first occurrence deterministically.
 */
export function cairoSlotToIso(ymd: string, minutes: number): string | null {
  const [yStr, mStr, dStr] = ymd.split("-");
  const baseUtc = Date.UTC(Number(yStr), Number(mStr) - 1, Number(dStr), 0, minutes, 0);
  // Egypt is UTC+2 (winter) or UTC+3 (summer); check candidate offsets in order [3, 2].
  for (const offsetHours of [3, 2]) {
    const candidate = new Date(baseUtc - offsetHours * 3600_000);
    const p = cairoParts(candidate);
    if (p.ymd === ymd && p.minutes === minutes) {
      return candidate.toISOString();
    }
  }
  return null;
}

export function isoToCairoMinutes(iso: string): number {
  return cairoParts(new Date(iso)).minutes;
}

export interface DaySlot {
  minutes: number;
  iso: string;
  label: string;
}

/** Build all existing 15-minute slots in [openMin, closeMin) for a Cairo date (DST-safe). */
export function buildDaySlots(openMin: number, closeMin: number, ymd: string): DaySlot[] {
  const slots: DaySlot[] = [];
  const seenIso = new Set<string>();
  const start = Math.max(0, Math.floor(openMin / 15) * 15);
  const end = Math.min(1440, closeMin);
  for (let m = start; m < end; m += 15) {
    const iso = cairoSlotToIso(ymd, m);
    if (!iso || seenIso.has(iso)) continue;
    seenIso.add(iso);
    slots.push({ minutes: m, iso, label: formatMinutes12h(m) });
  }
  return slots;
}
