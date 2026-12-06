import { cairoInstant, cairoMinutes } from "../../lib/cairo";

/** Clinic-day arithmetic. Everything is minutes since midnight in Africa/Cairo (the centre's clock).
 *
 * The day itself runs from midnight to midnight. Which hours of it the calendar draws is the
 * branch's own week (spec 05), so the grid and the booking dialog take a `DayWindow` rather than
 * assuming a fixed 9-to-11 day. A closing time of "00:00" means midnight at the end of that day
 * (see `endMinutes`), which is how a branch open 07:00 to 00:00 books its last slot.
 */
export const DAY_START = 0;
export const DAY_END = 24 * 60;
export const STEP = 15;
export const SLOTS = (DAY_END - DAY_START) / STEP; // 96
export const DURATIONS = [15, 30, 45, 60, 90, 120] as const;

/** The hours one day is drawn between, in minutes since midnight. */
export interface DayWindow {
  open: number;
  close: number;
}
/** Every hour of the day: the window a branch that has not set its own week falls back to. */
export const WHOLE_DAY: DayWindow = { open: DAY_START, close: DAY_END };

/** The centre's clock lives in lib/cairo.ts; re-exported so this module stays the one place the
 *  appointment code reaches for day arithmetic. */
export { addDays, cairoDay, cairoIso, cairoMinutes, cairoSpan, cairoToday } from "../../lib/cairo";

export function hhmm(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}
export function parseHhmm(text: string): number {
  const [h = 0, m = 0] = text.split(":").map(Number);
  return h * 60 + m;
}

/** A stored time as minutes since midnight, where a closing "00:00" is the end of the day.
 *  The server reads it the same way, so a day that closes at midnight covers 23:45. */
export function endMinutes(text: string): number {
  const minutes = parseHhmm(text);
  return minutes === 0 ? DAY_END : minutes;
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Pointer y inside a column to a snapped start minute, keeping the whole visit inside the day. */
export function snapStart(
  y: number,
  colHeight: number,
  durationMin: number,
  win: DayWindow = WHOLE_DAY,
): number {
  const raw = win.open + (y / colHeight) * (win.close - win.open);
  const snapped = Math.round(raw / STEP) * STEP;
  return clamp(snapped, win.open, win.close - durationMin);
}

/** Click on an empty column: the slot under the pointer (floor, not round). */
export function slotAt(y: number, colHeight: number, win: DayWindow = WHOLE_DAY): number {
  const raw = win.open + (y / colHeight) * (win.close - win.open);
  return clamp(Math.floor(raw / STEP) * STEP, win.open, win.close - STEP);
}

/** Dragging the bottom edge: the nearest duration the branch books, never past closing time. */
export function resizeDuration(
  endY: number,
  colHeight: number,
  startMin: number,
  durations: readonly number[] = DURATIONS,
  win: DayWindow = WHOLE_DAY,
): number {
  const endRaw = win.open + (endY / colHeight) * (win.close - win.open);
  const want = endRaw - startMin;
  const allowed: readonly number[] = durations.length > 0 ? durations : DURATIONS;
  let best: number = allowed[0] ?? DURATIONS[0];
  for (const d of allowed) {
    if (startMin + d > win.close) break;
    if (Math.abs(d - want) < Math.abs(best - want)) best = d;
  }
  return best;
}

/** The hours to draw a day between: the branch's own week, or, while it has none, the hours
 *  someone actually works that day, so a fresh branch is not a 24-hour empty grid. */
export function dayWindow(
  hours: { open: string; close: string; is_default: boolean } | null,
  doctors: { hours: { start: string; end: string } | null }[],
): DayWindow {
  if (hours && !hours.is_default) return { open: parseHhmm(hours.open), close: endMinutes(hours.close) };
  const spans = doctors.map((d) => d.hours).filter((h): h is { start: string; end: string } => h !== null);
  if (spans.length > 0) {
    const open = Math.min(...spans.map((h) => parseHhmm(h.start)));
    const close = Math.max(...spans.map((h) => endMinutes(h.end)));
    if (close > open) return { open, close };
  }
  return hours ? { open: parseHhmm(hours.open), close: endMinutes(hours.close) } : WHOLE_DAY;
}

/** Statuses that still hold their time on the calendar: a cancelled, no-show or postponed visit
 *  gives its slots back, exactly as the server releases them. */
const HOLDS_SLOT = new Set(["booked", "confirmed", "arrived", "progress", "done"]);

export interface DaySlot {
  start: number;
  /** A booking of the chosen length starting here would land on one already on the calendar. */
  taken: boolean;
}

/** The starts the booking dialog may offer for one doctor, one length and one day.

 *  The list is the doctor's hours for that day cut to the branch's hours, in the same 15-minute
 *  steps as the calendar, with the break left out (a break is not a time anyone can be booked).
 *  A start is taken when the visit would overlap an appointment that still holds its slots -
 *  overlap, not equality, so a 45-minute visit at 9:30 takes 9:00 out of a 60-minute booking.
 *  A wall clock that does not exist that day is left out, so no two times resolve to one instant.
 */
export function daySlots(
  day: string,
  doctor: number,
  col: {
    hours: { start: string; end: string; break_start?: string | null; break_end?: string | null } | null;
    busy?: string[];
  } | null,
  win: DayWindow,
  appointments: { id: number; doctor: { id: number }; start: string; end: string; status: string }[],
  duration: number,
  excludeId?: number,
): DaySlot[] {
  const hours = col?.hours ?? null;
  if (!hours) return [];
  const open = Math.max(win.open, parseHhmm(hours.start));
  const close = Math.min(win.close, endMinutes(hours.end));
  const breakStart = hours.break_start ? parseHhmm(hours.break_start) : null;
  const breakEnd = hours.break_end ? endMinutes(hours.break_end) : null;
  const busy = appointments
    .filter((a) => a.doctor.id === doctor && a.id !== excludeId && HOLDS_SLOT.has(a.status))
    .map((a) => {
      const start = cairoMinutes(a.start);
      const length = (new Date(a.end).getTime() - new Date(a.start).getTime()) / 60000;
      return { start, end: start + length };
    });
  // The doctor's own busy starts, from the server: they cover every branch and every counter, so
  // they know about bookings this payload never carried. The visit being edited does not block
  // itself, so its own span comes out of the list first.
  const edited = excludeId == null ? null : appointments.find((a) => a.id === excludeId);
  const editedSpan = edited
    ? { start: cairoMinutes(edited.start), end: cairoMinutes(edited.start) + (new Date(edited.end).getTime() - new Date(edited.start).getTime()) / 60000 }
    : null;
  const busyStarts = (col?.busy ?? [])
    .map(parseHhmm)
    .filter((b) => !editedSpan || b < editedSpan.start || b >= editedSpan.end);
  const out: DaySlot[] = [];
  const offered = new Set<number>();
  for (let m = open; m + duration <= close; m += STEP) {
    // A wall clock the zone skips is not a time anyone can be booked at: on the day summer time
    // starts, 00:00 to 00:45 never happen. Dropping it also keeps two chips off one instant.
    const instant = cairoInstant(day, m);
    if (instant === null || offered.has(instant)) continue;
    offered.add(instant);
    const end = m + duration;
    if (breakStart !== null && breakEnd !== null && m < breakEnd && end > breakStart) continue;
    const clash = busy.some((b) => m < b.end && end > b.start) || busyStarts.some((b) => m <= b && b < end);
    out.push({ start: m, taken: clash });
  }
  return out;
}

/** The busy starts the grid has to draw, and why.
 *
 *  The server's busy list is the whole picture for the doctor that day, so it includes the visits
 *  the grid draws. A band under a drawn visit would say the same time twice, so those come out.
 *  But the filter is about which visits a person wants to look at, not about whether the doctor is
 *  free: a visit the filter hides is still a visit, so its band stays and says the time is taken
 *  rather than leaving an unexplained block (Main, 6 Dec).
 */
export function busyBands(
  doctor: number,
  busy: string[] | undefined,
  appointments: { doctor: { id: number }; start: string; end: string; status: string }[],
  filter: string = "all",
): { start: number; hidden: boolean }[] {
  const span = (a: { start: string; end: string }) => {
    const s = cairoMinutes(a.start);
    return { s, e: s + (new Date(a.end).getTime() - new Date(a.start).getTime()) / 60000 };
  };
  const held = appointments.filter((a) => a.doctor.id === doctor && HOLDS_SLOT.has(a.status));
  // A cancelled visit holds no slot, so what the filter draws is always a subset of what is held.
  const drawn = held.filter((a) => filter === "all" || a.status === filter).map(span);
  return (busy ?? [])
    .map(parseHhmm)
    .filter((m) => !drawn.some((d) => m >= d.s && m < d.e))
    .map((start) => ({ start, hidden: held.some((a) => { const d = span(a); return start >= d.s && start < d.e; }) }));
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
  if (start < parseHhmm(h.start) || end > endMinutes(h.end)) return false;
  if (h.break_start && h.break_end && start < endMinutes(h.break_end) && end > parseHhmm(h.break_start)) return false;
  return true;
}
