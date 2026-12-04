import { appointmentsCount, doctorsCount, minutesText, rangeText } from "../lib/plural";

describe("Arabic counted nouns", () => {
  it("doctors agree with the number at every range", () => {
    expect(doctorsCount(0)).toBe("لا أطباء");
    expect(doctorsCount(1)).toBe("طبيب واحد");
    expect(doctorsCount(2)).toBe("طبيبان");
    expect(doctorsCount(3)).toBe("3 أطباء");
    expect(doctorsCount(5)).toBe("5 أطباء");
    expect(doctorsCount(10)).toBe("10 أطباء");
    expect(doctorsCount(11)).toBe("11 طبيبًا");
    expect(doctorsCount(100)).toBe("100 طبيبًا");
    expect(doctorsCount(101)).toBe("101 طبيبًا");
    expect(doctorsCount(102)).toBe("102 طبيبين");
    expect(doctorsCount(103)).toBe("103 أطباء");
    expect(doctorsCount(110)).toBe("110 أطباء");
    expect(doctorsCount(111)).toBe("111 طبيبًا");
  });
  it("appointments too", () => {
    expect(appointmentsCount(1)).toBe("موعد واحد");
    expect(appointmentsCount(2)).toBe("موعدان");
    expect(appointmentsCount(4)).toBe("4 مواعيد");
    expect(appointmentsCount(56)).toBe("56 موعدًا");
    expect(appointmentsCount(102)).toBe("102 موعدين");
    expect(appointmentsCount(101)).toBe("101 موعدًا");
  });
  it("durations and ranges are wrapped in direction isolates", () => {
    expect(minutesText(30)).toBe("\u206730 د\u2069");
    expect(rangeText("09:00", "17:00")).toBe("\u206609:00–17:00\u2069");
  });
});
