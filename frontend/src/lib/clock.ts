import { cairoMinutes } from "./cairo";

/** The app's one clock-time format: 12-hour with the Latin letters AM and PM, which is how the
 *  owner asked for every time on every screen. Nothing else formats an hour: screens call these,
 *  so a 24-hour "14:30" cannot leak onto one page while the rest say "2:30 PM".
 *
 *  Values keep travelling as "HH:mm" 24-hour text - that is what the server stores and compares -
 *  so this file is presentation and parsing only. `clockText` and `parseClock` are inverses.
 */
const AM = "AM";
const PM = "PM";

/** Minutes since midnight to "9:05 AM". Midnight is 12:00 AM and noon is 12:00 PM, never 0:00 or
 *  "12:00 AM". A value outside the day wraps, so arithmetic that ends at 24:00 still reads. */
export function clockText(minutes: number): string {
  const day = ((Math.trunc(minutes) % 1440) + 1440) % 1440;
  const hour = Math.floor(day / 60);
  const h12 = hour % 12 === 0 ? 12 : hour % 12;
  const mm = String(day % 60).padStart(2, "0");
  return `${h12}:${mm} ${hour < 12 ? AM : PM}`;
}

/** The hour alone, for a calendar gutter: "9 AM". The minutes are on the appointments. */
export function hourText(minutes: number): string {
  const day = ((Math.trunc(minutes) % 1440) + 1440) % 1440;
  const hour = Math.floor(day / 60);
  return `${hour % 12 === 0 ? 12 : hour % 12} ${hour < 12 ? AM : PM}`;
}

/** An instant to the centre's clock, 12-hour: "2:30 PM". */
export function clockFromIso(iso: string): string {
  return clockText(cairoMinutes(iso));
}

const CLOCK = /^(\d{1,2}):(\d{2})(?:\s*([AP])\.?M\.?)?$/i;

/** 12-hour text back to minutes since midnight, or null when it is not a time at all.
 *  "12:30 AM" is 30, "12:30 PM" is 750, "1:00 AM" is 60, "11:59 PM" is 1439. Text with no AM or PM
 *  is read as 24-hour, so a value carried over from an older screen still lands on the same minute. */
export function parseClock(text: string): number | null {
  const m = CLOCK.exec(text.trim());
  if (!m) return null;
  const hour = Number(m[1]);
  const minute = Number(m[2]);
  if (minute > 59) return null;
  const meridiem = m[3]?.toUpperCase();
  if (!meridiem) return hour > 23 ? null : hour * 60 + minute;
  if (hour < 1 || hour > 12) return null;
  return ((hour % 12) + (meridiem === "P" ? 12 : 0)) * 60 + minute;
}
