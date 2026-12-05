import { clockFromIso, clockText, hourText, parseClock } from "../lib/clock";

describe("the clock format", () => {
  it("reads minutes as 12-hour text with AM and PM", () => {
    expect(clockText(570)).toBe("9:30 AM");
    expect(clockText(0)).toBe("12:00 AM"); // midnight is 12, never 0
    expect(clockText(720)).toBe("12:00 PM"); // noon is 12 PM, never 12 AM
    expect(clockText(60)).toBe("1:00 AM");
    expect(clockText(1439)).toBe("11:59 PM");
    expect(clockText(23 * 60)).toBe("11:00 PM");
  });

  it("keeps the hour for a gutter", () => {
    expect(hourText(540)).toBe("9 AM");
    expect(hourText(0)).toBe("12 AM");
    expect(hourText(720)).toBe("12 PM");
    expect(hourText(13 * 60)).toBe("1 PM");
  });

  it("reads an instant on the centre's clock, summer and winter", () => {
    expect(clockFromIso("2026-12-04T10:30:00Z")).toBe("12:30 PM"); // Cairo is UTC+2 in December
    expect(clockFromIso("2026-07-04T10:30:00Z")).toBe("1:30 PM"); // and UTC+3 while summer time runs
    expect(clockFromIso("2026-12-04T22:00:00Z")).toBe("12:00 AM"); // the next day, just after midnight
  });

  it("parses 12-hour text back to the minute", () => {
    expect(parseClock("12:30 AM")).toBe(30);
    expect(parseClock("12:30 PM")).toBe(750);
    expect(parseClock("1:00 AM")).toBe(60);
    expect(parseClock("11:59 PM")).toBe(1439);
    expect(parseClock("12:00 AM")).toBe(0);
    expect(parseClock("12:00 PM")).toBe(720);
    expect(parseClock("12:30am")).toBe(30);
    expect(parseClock(" 9:05 p.m. ")).toBe(21 * 60 + 5);
  });

  it("reads 24-hour text as 24-hour, so an older value still lands on the same minute", () => {
    expect(parseClock("14:30")).toBe(14 * 60 + 30);
    expect(parseClock("09:00")).toBe(9 * 60);
  });

  it("refuses text that is not a time", () => {
    expect(parseClock("13:00 PM")).toBeNull(); // no 13 on a 12-hour clock
    expect(parseClock("0:30 AM")).toBeNull();
    expect(parseClock("9:60")).toBeNull();
    expect(parseClock("24:00")).toBeNull();
    expect(parseClock("")).toBeNull();
    expect(parseClock("abc")).toBeNull();
    expect(parseClock("9")).toBeNull();
  });

  it("round-trips every minute of the day", () => {
    for (let m = 0; m < 1440; m += 1) expect(parseClock(clockText(m))).toBe(m);
    for (const text of ["12:30 AM", "12:30 PM", "1:00 AM", "11:59 PM"]) {
      const minutes = parseClock(text);
      expect(minutes).not.toBeNull();
      expect(clockText(minutes as number)).toBe(text);
    }
  });
});
