/** Clinic-day arithmetic. Everything is minutes since midnight in Africa/Cairo (the centre's clock). */
export const DAY_START = 9 * 60;
export const DAY_END = 23 * 60;
export const STEP = 15;
export const SLOTS = (DAY_END - DAY_START) / STEP; // 56
export const DURATIONS = [15, 30, 45, 60, 90, 120] as const;

const parts = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

function cairoParts(d: Date) {
  const o: Record<string, string> = {};
  for (const p of parts.formatToParts(d)) o[p.type] = p.value;
  return { day: `${o.year}-${o.month}-${o.day}`, minutes: Number(o.hour) * 60 + Number(o.minute) };
}

/** The zone's own offset from UTC at an instant, read from the zone rather than assumed. */
function cairoOffsetMs(instantMs: number): number {
  const p = cairoParts(new Date(instantMs));
  const [y = 0, m = 1, d = 1] = p.day.split("-").map(Number);
  const wall = Date.UTC(y, m - 1, d, 0, p.minutes);
  return wall - Math.floor(instantMs / 60_000) * 60_000;
}

export const cairoDay = (iso: string) => cairoParts(new Date(iso)).day;
export const cairoMinutes = (iso: string) => cairoParts(new Date(iso)).minutes;
export const cairoToday = (now = new Date()) => cairoParts(now).day;

/** ISO instant (with offset) for a Cairo wall-clock day and minute of day. */
export function cairoIso(day: string, minutes: number): string {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const wall = Date.UTC(y, m - 1, d, 0, minutes);
  // The zone's offset at that day, not a fixed +2: Egypt runs UTC+3 while summer time is in force.
  let utc = wall - cairoOffsetMs(wall);
  const seen = cairoParts(new Date(utc));
  const want = wall;
  const got = Date.UTC(+seen.day.slice(0, 4), +seen.day.slice(5, 7) - 1, +seen.day.slice(8, 10), 0, seen.minutes);
  utc += want - got;
  return new Date(utc).toISOString();
}

export function addDays(day: string, n: number): string {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return t.toISOString().slice(0, 10);
}

export function hhmm(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}
export function parseHhmm(text: string): number {
  const [h = 0, m = 0] = text.split(":").map(Number);
  return h * 60 + m;
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Pointer y inside a column to a snapped start minute, keeping the whole visit inside the day. */
export function snapStart(y: number, colHeight: number, durationMin: number): number {
  const raw = DAY_START + (y / colHeight) * (DAY_END - DAY_START);
  const snapped = Math.round(raw / STEP) * STEP;
  return clamp(snapped, DAY_START, DAY_END - durationMin);
}

/** Click on an empty column: the slot under the pointer (floor, not round). */
export function slotAt(y: number, colHeight: number): number {
  const raw = DAY_START + (y / colHeight) * (DAY_END - DAY_START);
  return clamp(Math.floor(raw / STEP) * STEP, DAY_START, DAY_END - STEP);
}

/** Dragging the bottom edge: the nearest duration the branch books, never past closing time. */
export function resizeDuration(
  endY: number,
  colHeight: number,
  startMin: number,
  durations: readonly number[] = DURATIONS,
): number {
  const endRaw = DAY_START + (endY / colHeight) * (DAY_END - DAY_START);
  const want = endRaw - startMin;
  const allowed: readonly number[] = durations.length > 0 ? durations : DURATIONS;
  let best: number = allowed[0] ?? DURATIONS[0];
  for (const d of allowed) {
    if (startMin + d > DAY_END) break;
    if (Math.abs(d - want) < Math.abs(best - want)) best = d;
  }
  return best;
}

export const LATE_STATUSES = new Set(["booked", "confirmed"]);
/** "Late" is never stored: a booked or confirmed visit whose time has passed without arrival. */
export function isLate(status: string, startIso: string, now: Date): boolean {
  return LATE_STATUSES.has(status) && new Date(startIso).getTime() <= now.getTime();
}

/** Does [start, end) sit inside the doctor's hours and clear of the break? Same rule the server enforces. */
export function fitsHours(
  h: { start: string; end: string; break_start?: string | null; break_end?: string | null } | null,
  start: number,
  end: number,
): boolean {
  if (!h) return false;
  if (start < parseHhmm(h.start) || end > parseHhmm(h.end)) return false;
  if (h.break_start && h.break_end && start < parseHhmm(h.break_end) && end > parseHhmm(h.break_start)) return false;
  return true;
}
