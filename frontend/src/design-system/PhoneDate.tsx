/** A date on a phone: the day and the month, with the year only when it is not this year.
 *  A request from last December must never read as this December on a screen where money is
 *  approved, and the year on every row costs about 20px a column on a 360px screen (hosting, 7 Dec).
 *  The rule lives here, once, so every money table gets the same date and nobody patches it in. */
const dayMonth = new Intl.DateTimeFormat("ar-EG-u-nu-latn", {
  day: "numeric",
  month: "long",
  timeZone: "UTC",
});
const yearInCairo = () =>
  new Intl.DateTimeFormat("en-CA", { year: "numeric", timeZone: "Africa/Cairo" }).format(new Date()).slice(0, 4);

export function PhoneDate({ iso }: { iso: string | null | undefined }) {
  if (!iso) return <>—</>;
  const day = iso.slice(0, 10);
  const year = day.slice(0, 4);
  const current = year === yearInCairo();
  return (
    <span className="date">
      {dayMonth.format(new Date(`${day}T12:00:00Z`))}
      <span className={current ? "date__year date__year--current" : "date__year"}> {year}</span>
    </span>
  );
}
