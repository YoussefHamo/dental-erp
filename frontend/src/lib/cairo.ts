/** The centre's clock. Every time the app shows or compares is wall-clock in Africa/Cairo, read
 *  from the zone rather than assumed: Egypt runs UTC+3 while summer time is in force. */

const parts = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

export function cairoParts(d: Date) {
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

/** The instant a Cairo wall-clock day and minute of day resolves to, or null when that wall clock
 *  never happens: on the day summer time starts the clock jumps 00:00 to 01:00, so 00:00 to 00:59
 *  do not exist. An hour that happens twice - the day summer time ends - resolves to its first pass,
 *  which is the one rule this app uses: one wall clock, one instant, so the grid can never offer the
 *  same instant under two times. */
export function cairoInstant(day: string, minutes: number): number | null {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const wall = Date.UTC(y, m - 1, d, 0, minutes);
  const found: number[] = [];
  // The zone's offset either side of the wall clock, not a fixed +2: Egypt runs UTC+3 in summer.
  for (const probe of [wall - 36 * 3_600_000, wall, wall + 36 * 3_600_000]) {
    const instant = wall - cairoOffsetMs(probe);
    const parts = cairoParts(new Date(instant));
    if (parts.day === day && parts.minutes === minutes) found.push(instant);
  }
  return found.length === 0 ? null : Math.min(...found);
}

const DAY_MINUTES = 24 * 60;

/** The first instant whose Cairo date is `day`: 01:00 local on the day summer time starts, because
 *  midnight never happens there. The server reads its day boundaries the same way. */
export function cairoDayStart(day: string): number {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const wall = Date.UTC(y, m - 1, d, 0, 0);
  let cursor = wall - cairoOffsetMs(wall - 3 * 3_600_000) - 3 * 3_600_000;
  for (let i = 0; i < 25; i += 1) {
    if (cairoParts(new Date(cursor)).day === day) return cursor;
    cursor += 15 * 60_000;
  }
  return wall - cairoOffsetMs(wall);
}

/** ISO instant (with offset) for a Cairo wall-clock day and minute of day. `minutes` may run to
 *  1440 or past it: that is the end of the day, which is the next day's first instant. A wall clock
 *  the zone skips resolves to the next instant it does have, so a stray value still lands on one. */
export function cairoIso(day: string, minutes: number): string {
  if (minutes >= DAY_MINUTES) return new Date(cairoDayStart(addDays(day, Math.floor(minutes / DAY_MINUTES)))).toISOString();
  const exact = cairoInstant(day, minutes);
  if (exact !== null) return new Date(exact).toISOString();
  for (let extra = 15; minutes + extra < DAY_MINUTES; extra += 15) {
    const next = cairoInstant(day, minutes + extra);
    if (next !== null) return new Date(next).toISOString();
  }
  return new Date(cairoDayStart(addDays(day, 1))).toISOString();
}

/** The two instants of a visit: the end is the start instant plus the length, never the wall clock
 *  plus the length. On a night that repeats an hour, wall-clock arithmetic would stretch a 15-minute
 *  visit to 75; instants cannot. */
export function cairoSpan(day: string, minutes: number, durationMin: number): { start: string; end: string } {
  const start = Date.parse(cairoIso(day, minutes));
  return { start: new Date(start).toISOString(), end: new Date(start + durationMin * 60_000).toISOString() };
}

export function addDays(day: string, n: number): string {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return t.toISOString().slice(0, 10);
}
