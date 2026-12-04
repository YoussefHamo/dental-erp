import { formatLongDate, toWesternDigits } from "../lib/format";

describe("numerals", () => {
  it("converts Arabic-Indic and Persian digits to Western", () => {
    expect(toWesternDigits("٠١٢٣٤٥٦٧٨٩ ۰۱۲")).toBe("0123456789 012");
  });
  it("formats dates with Western digits under the Arabic locale", () => {
    const s = formatLongDate(new Date("2026-12-04T10:00:00Z"));
    expect(s).toMatch(/4/);
    expect(s).not.toMatch(/[٠-٩]/);
  });
});
