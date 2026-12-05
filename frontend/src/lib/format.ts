/** Western (0-9) numerals everywhere, including under the Arabic locale (UI_UX.md). */

const EASTERN_ARABIC = "٠١٢٣٤٥٦٧٨٩";
const PERSIAN = "۰۱۲۳۴۵۶۷۸۹";

/** Normalise any Arabic-Indic digits in user input to Western digits. */
export function toWesternDigits(input: string): string {
  return input.replace(/[٠-٩۰-۹]/g, (ch) => {
    const a = EASTERN_ARABIC.indexOf(ch);
    return String(a >= 0 ? a : PERSIAN.indexOf(ch));
  });
}

const dateFmt = new Intl.DateTimeFormat("ar-EG-u-nu-latn-ca-gregory", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "Africa/Cairo",
});

const shortFmt = new Intl.DateTimeFormat("ar-EG-u-nu-latn-ca-gregory", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "Africa/Cairo",
});

/** "4 ديسمبر 2026" with Latin digits: the same words as the long form, without the weekday.
 *  Used wherever a date is shown as a value rather than in a sentence, so no field in the app
 *  ever prints a bare numeric date that could be read day-first or month-first. */
export function formatShortDate(d: Date): string {
  return shortFmt.format(d);
}

/** "الجمعة 4 ديسمبر 2026" with Latin digits, in the centre's timezone. */
export function formatLongDate(d: Date): string {
  return dateFmt.format(d);
}
