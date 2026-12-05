const CAIRO_STAMP = new Intl.DateTimeFormat("en-GB", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "Africa/Cairo",
});

/** "04/12/2026 01:40" in the centre's timezone, from an ISO instant. */
export function cairoStamp(iso: string): string {
  return CAIRO_STAMP.format(new Date(iso)).replace(",", "");
}
