import { clockFromIso } from "../../lib/clock";

const CAIRO_DATE = new Intl.DateTimeFormat("en-GB", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: "Africa/Cairo",
});

/** "04/12/2026 1:40 PM" in the centre's timezone, from an ISO instant. The hour comes from the one
 *  clock helper, so a stamp on a shift screen and a time in a table never disagree. */
export function cairoStamp(iso: string): string {
  return `${CAIRO_DATE.format(new Date(iso))} ${clockFromIso(iso)}`;
}
