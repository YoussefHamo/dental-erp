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
