/** Arabic counted nouns. Number and noun agree by range: 1, 2, 3-10, 11+ (and 0); 102 takes the dual again. Written so
 *  the doctor count reads right whatever the doctors' gender: أطباء, not دكاترة. */
export interface Forms { zero: string; one: string; two: string; dual: string; few: string; many: string }

export function countAr(n: number, f: Forms): string {
  if (n === 0) return f.zero;
  if (n === 1) return f.one;
  if (n === 2) return f.two;
  const r = n % 100;
  if (r === 2) return `${n} ${f.dual}`; // 102, 202: the dual after the hundred
  if (r >= 3 && r <= 10) return `${n} ${f.few}`;
  return `${n} ${f.many}`;
}

export const doctorsCount = (n: number) =>
  countAr(n, { zero: "لا أطباء", one: "طبيب واحد", two: "طبيبان", dual: "طبيبين", few: "أطباء", many: "طبيبًا" });
export const appointmentsCount = (n: number) =>
  countAr(n, { zero: "لا مواعيد", one: "موعد واحد", two: "موعدان", dual: "موعدين", few: "مواعيد", many: "موعدًا" });

export const permissionsCount = (n: number) =>
  countAr(n, { zero: "لا صلاحيات", one: "صلاحية واحدة", two: "صلاحيتان", dual: "صلاحية", few: "صلاحيات", many: "صلاحية" });
export const peopleCount = (n: number) =>
  countAr(n, { zero: "لا أحد", one: "شخص واحد", two: "شخصان", dual: "شخصين", few: "أشخاص", many: "شخصًا" });
export const overridesCount = (n: number) =>
  countAr(n, { zero: "لا استثناءات", one: "استثناء واحد", two: "استثناءان", dual: "استثناءين", few: "استثناءات", many: "استثناء" });
export const invoicesCount = (n: number) =>
  countAr(n, { zero: "لا فواتير", one: "فاتورة واحدة", two: "فاتورتان", dual: "فاتورتين", few: "فواتير", many: "فاتورة" });
export const clinicsCount = (n: number) =>
  countAr(n, { zero: "لا عيادات", one: "عيادة واحدة", two: "عيادتان", dual: "عيادتين", few: "عيادات", many: "عيادة" });

/** The noun that follows a clinic count, without repeating the number: "13 عيادة", "4 عيادات". */
export const clinicsUnit = (n: number) => {
  const r = n % 100;
  return r >= 3 && r <= 10 ? "عيادات" : "عيادة";
};

/** Bidi isolates so a number and its unit keep their order inside any surrounding text:
 *  "30 د" reads number first, then the unit, right to left. Time ranges stay left to right. */
const RLI = "\u2067", LRI = "\u2066", PDI = "\u2069";
export const minutesText = (n: number) => `${RLI}${n} د${PDI}`;
export const rangeText = (a: string, b: string) => `${LRI}${a}–${b}${PDI}`;
export const percentText = (n: number) => `${LRI}${n}%${PDI}`;
